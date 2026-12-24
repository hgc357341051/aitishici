package main

import (
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"os"
	"os/signal"
	"path/filepath"
	"syscall"
	"time"

	"promptenhancer/internal/enhancer"
	"promptenhancer/internal/generator"
	"promptenhancer/internal/httpapi"
	"promptenhancer/internal/provider"
	"promptenhancer/internal/runtime"
	"promptenhancer/internal/secrets"
	"promptenhancer/internal/service"
	"promptenhancer/internal/store"
)

// runCLI 分发子命令；默认子命令装配并启动 HTTP 服务。
func runCLI(args []string) int {
	if len(args) > 0 {
		switch args[0] {
		case "--healthcheck":
			return healthcheck(args[1:])
		case "--migrate":
			return migrate(args[1:])
		}
	}
	cfg, err := runtime.Resolve()
	if err != nil {
		_ = runtime.ReportStartupFailure(cfg.LogFile, err)
		return 1
	}
	return serve(cfg)
}

func serve(cfg runtime.Runtime) int {
	cipher, err := secrets.New(cfg.MachineID)
	if err != nil {
		_ = runtime.ReportStartupFailure(cfg.LogFile, err)
		return 1
	}
	modelRepo, err := store.NewModels(cfg.DataDir, cipher)
	if err != nil {
		_ = runtime.ReportStartupFailure(cfg.LogFile, fmt.Errorf("DATA_DIR 初始化失败: %w", err))
		return 1
	}
	sessionRepo, err := store.NewSessions(cfg.DataDir)
	if err != nil {
		_ = runtime.ReportStartupFailure(cfg.LogFile, fmt.Errorf("会话目录初始化失败: %w", err))
		return 1
	}
	sceneRepo, err := store.NewScenes(cfg.DataDir)
	if err != nil {
		_ = runtime.ReportStartupFailure(cfg.LogFile, fmt.Errorf("场景目录初始化失败: %w", err))
		return 1
	}
	groupRepo, err := store.NewGroups(cfg.DataDir)
	if err != nil {
		_ = runtime.ReportStartupFailure(cfg.LogFile, fmt.Errorf("分组目录初始化失败: %w", err))
		return 1
	}
	registry := provider.NewRegistry()
	models := service.NewModels(modelRepo, registry, groupRepo)
	sessions := service.NewSessions(sessionRepo)
	scenes := service.NewScenes(sceneRepo)
	groups := service.NewGroups(groupRepo, modelRepo)
	engine := enhancer.NewService(models, registry, sessionRepo, scenes)
	gen := generator.NewService(models, registry)
	handler := httpapi.NewRouter(httpapi.Deps{
		Models: models, Groups: groups, Scenes: scenes, Sessions: sessions,
		Enhancer: engine, Generator: gen, DevUID: cfg.DevIdentity(), WebDir: cfg.WebDir,
	})
	listener, err := listen(cfg)
	if err != nil {
		_ = runtime.ReportStartupFailure(cfg.LogFile, fmt.Errorf("监听失败: %w", err))
		return 1
	}
	server := &http.Server{
		Handler: handler, ReadHeaderTimeout: 5 * time.Second, IdleTimeout: 60 * time.Second,
	}
	serveErr := make(chan error, 1)
	go func() { serveErr <- server.Serve(listener) }()
	stop := make(chan os.Signal, 1)
	signal.Notify(stop, os.Interrupt, syscall.Signal(15))
	select {
	case <-stop:
	case err = <-serveErr:
		log.Printf("http_server_stopped: %v", err)
	}
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	_ = server.Shutdown(ctx)
	closeSocket(listener, cfg)
	return 0
}

func listen(cfg runtime.Runtime) (net.Listener, error) {
	if cfg.IsLocalDev() {
		return net.Listen("tcp", "127.0.0.1:"+cfg.Port)
	}
	if err := os.MkdirAll(filepath.Dir(cfg.SocketPath), 0755); err != nil {
		return nil, err
	}
	if err := closeSocket(nil, cfg); err != nil {
		return nil, err
	}
	ln, err := net.Listen("unix", cfg.SocketPath)
	if err != nil {
		return nil, err
	}
	// 网关进程可能与包用户不同；Go 创建 socket 时受 umask 影响可能只有 0755，
	// 必须显式放宽到 0666，否则网关连不上直接 502（仅非 dev 走 Unix Socket）。
	if err := os.Chmod(cfg.SocketPath, 0666); err != nil {
		_ = ln.Close()
		return nil, err
	}
	return ln, nil
}

// closeSocket 删除前先 lstat 判符号链接，绝不递归删除。
func closeSocket(listener net.Listener, cfg runtime.Runtime) error {
	if listener != nil {
		_ = listener.Close()
	}
	if cfg.IsLocalDev() {
		return nil
	}
	fi, err := os.Lstat(cfg.SocketPath)
	if errors.Is(err, os.ErrNotExist) {
		return nil
	}
	if err != nil {
		return err
	}
	if fi.Mode()&os.ModeSymlink != 0 {
		return errors.New("app.sock 是符号链接，拒绝删除")
	}
	return os.Remove(cfg.SocketPath)
}

func healthcheck(args []string) int {
	if len(args) == 0 {
		fmt.Fprintln(os.Stderr, "healthcheck 需要 socket 路径")
		return 1
	}
	socket := args[0]
	transport := &http.Transport{
		DialContext: func(ctx context.Context, _, _ string) (net.Conn, error) {
			return (&net.Dialer{Timeout: 2 * time.Second}).DialContext(ctx, "unix", socket)
		},
	}
	client := &http.Client{Transport: transport, Timeout: 2 * time.Second}
	resp, err := client.Get("http://unix/api/v1/health")
	if err != nil {
		fmt.Fprintf(os.Stderr, "healthcheck 失败: %v\n", err)
		return 1
	}
	defer resp.Body.Close()
	body, err := io.ReadAll(io.LimitReader(resp.Body, 4096))
	if err != nil || resp.StatusCode != http.StatusOK {
		fmt.Fprintln(os.Stderr, "healthcheck 失败: HTTP 状态异常")
		return 1
	}
	var envelope struct {
		Code int `json:"code"`
	}
	if json.Unmarshal(body, &envelope) != nil || envelope.Code != 0 {
		fmt.Fprintln(os.Stderr, "healthcheck 失败: 响应信封异常")
		return 1
	}
	return 0
}

func migrate(args []string) int {
	fs := flag.NewFlagSet("migrate", flag.ContinueOnError)
	dataDir := fs.String("data-dir", "", "DATA_DIR 路径")
	if fs.Parse(args) != nil || *dataDir == "" {
		fmt.Fprintln(os.Stderr, "migrate 需要 --data-dir")
		return 1
	}
	path := filepath.Join(*dataDir, "schema_version.json")
	data, err := os.ReadFile(path)
	if errors.Is(err, os.ErrNotExist) {
		if err = os.MkdirAll(*dataDir, 0700); err != nil {
			fmt.Fprintf(os.Stderr, "migrate 失败: %v\n", err)
			return 1
		}
		if err = store.WriteFileAtomic(path, []byte(`{"version":1}`+"\n"), 0600); err != nil {
			fmt.Fprintf(os.Stderr, "migrate 失败: %v\n", err)
			return 1
		}
		return 0
	}
	if err != nil {
		fmt.Fprintf(os.Stderr, "migrate 失败: %v\n", err)
		return 1
	}
	var doc struct {
		Version int `json:"version"`
	}
	if json.Unmarshal(data, &doc) != nil || doc.Version != 1 {
		fmt.Fprintln(os.Stderr, "migrate 失败: schema_version 不匹配，拒绝猜测结构")
		return 1
	}
	return 0
}
