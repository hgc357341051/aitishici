//go:build windows

// Windows 独立桌面版入口：WebView2 内嵌窗口（不依赖浏览器）。
// 直接复用 server/internal 的全部业务包与 web/dist 的前端产物，不改动任何
// fnOS 应用代码，也不依赖 fnOS 网关注入、Unix Socket 或 TRIM_* 环境变量。
//
// 由 desktop/build.py 复制到隔离构建目录 server/cmd/desktop/ 后编译，以满足
// Go internal 包的目录可见性规则；原始 server/ 与 package/ 全程只读。
//
// 生命周期契约：
//   - 单实例：命名互斥锁保证同一时刻只有一个进程；二次启动静默退出，不叠加进程。
//   - 前台窗口：WebView2 内嵌 UI；窗口 × 与注入的退出动作都走同一收尾路径，
//     HTTP server、监听器与全部子 goroutine 结束，不留后台残留。
//   - 临时文件：运行期产物统一收进 base/run-<时间戳>/（www 释放等），正常退出
//     即删；进程被强杀遗留的 run 目录在下一次启动时检测回收（清不掉只告警）。
//   - 持久数据（models/sessions/scenes/machine-id/desktop.log）不在清理范围。
package main

import (
	"context"
	"crypto/rand"
	"crypto/sha256"
	"embed"
	"encoding/hex"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"io/fs"
	"log"
	"net"
	"net/http"
	"os"
	"os/signal"
	"path/filepath"
	"sort"
	"strings"
	"sync"
	"syscall"
	"time"
	"unsafe"

	webview "github.com/jchv/go-webview2"

	"promptenhancer/internal/enhancer"
	"promptenhancer/internal/generator"
	"promptenhancer/internal/httpapi"
	"promptenhancer/internal/provider"
	"promptenhancer/internal/secrets"
	"promptenhancer/internal/service"
	"promptenhancer/internal/store"
)

//go:embed all:www
var embeddedWWW embed.FS

const (
	appPrefix  = "/app/prompt-enhancer"
	desktopUID = "1000"
	appTitle   = "AI 提示词增强器"

	// mutexName 是全局命名互斥锁；跨进程、与安装路径无关（同机单实例）。
	mutexName = "Local\\PromptEnhancerDesktop"
	// quitPath 由注入的退出桥调用；只有桌面壳进程注册，外部进程无法触发。
	quitPath = appPrefix + "/api/v1/desktop/quit"
	// staleRunAge 超过该时长的 run 目录视为强杀残留，启动时回收。
	staleRunAge = 5 * time.Minute
)

// appVersion 由 build.py 从 package/manifest 通过 -ldflags -X 注入，版本唯一来源不变。
var appVersion = "dev"

// shutdownContext 汇聚退出路径（退出按钮 / 窗口 × / 信号），由统一收尾消费。
type shutdownContext struct {
	mu     sync.Mutex
	reason string
	ch     chan struct{}
}

func newShutdown() *shutdownContext {
	return &shutdownContext{ch: make(chan struct{})}
}

func (s *shutdownContext) trigger(reason string) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.reason == "" {
		s.reason = reason
		close(s.ch)
	}
}

func (s *shutdownContext) wait() string {
	<-s.ch
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.reason
}

func main() {
	os.Exit(run(os.Args[1:]))
}

func run(args []string) int {
	cli := flag.NewFlagSet("prompt-enhancer-desktop", flag.ContinueOnError)
	dataDirFlag := cli.String("data-dir", "", "数据与密钥目录（默认 %LOCALAPPDATA%\\PromptEnhancer）")
	portFlag := cli.Int("port", 0, "监听端口（0=自动分配本机空闲端口）")
	machineIDFlag := cli.String("machine-id", "", "覆盖密钥派生用的机器 ID（默认在本机数据目录生成并持久化）")
	selfTest := cli.Bool("selftest", false, "启动并自检健康接口与静态资源后退出（无窗口）")
	showVersion := cli.Bool("version", false, "打印版本后退出")
	if err := cli.Parse(args); err != nil {
		return 2
	}
	if *showVersion {
		fmt.Println("prompt-enhancer-desktop " + appVersion)
		return 0
	}
	if *portFlag < 0 || *portFlag > 65535 {
		fmt.Fprintln(os.Stderr, "--port 必须在 0-65535 之间")
		return 2
	}

	base, err := resolveBaseDir(*dataDirFlag)
	if err != nil {
		fmt.Fprintln(os.Stderr, "定位数据目录失败:", err)
		return 1
	}
	if err := os.MkdirAll(base, 0700); err != nil {
		fmt.Fprintln(os.Stderr, "创建数据目录失败:", err)
		return 1
	}
	logFile, err := os.OpenFile(filepath.Join(base, "desktop.log"), os.O_CREATE|os.O_WRONLY|os.O_APPEND, 0600)
	if err != nil {
		fmt.Fprintln(os.Stderr, "打开日志失败:", err)
		return 1
	}
	defer logFile.Close()
	log.SetOutput(io.MultiWriter(os.Stderr, logFile))
	log.SetFlags(log.LstdFlags | log.Lmicroseconds)
	log.Printf("desktop_start version=%s base=%s", appVersion, base)

	// 异常退出残留回收：上一次运行若被强杀，run 目录会遗留；本次启动时清理。
	if removed, warn := cleanStaleRuns(base); warn != "" {
		log.Printf("stale_run_cleanup_warn: %s", warn)
	} else if removed > 0 {
		log.Printf("stale_run_cleanup: removed %d stale run dirs", removed)
	}

	// 单实例：拿不到互斥锁说明已有实例在跑，直接退出（不叠加第二个常驻进程）。
	releaseMutex, err := acquireSingleInstance()
	if err != nil {
		log.Printf("desktop_failed: 已有实例在运行（互斥锁被占用），本次启动退出")
		return 0
	}
	defer releaseMutex()

	machineID, err := resolveMachineID(base, *machineIDFlag)
	if err != nil {
		log.Printf("desktop_failed: 机器 ID 初始化失败: %v", err)
		return 1
	}
	runDir, err := prepareRunDir(base)
	if err != nil {
		log.Printf("desktop_failed: 运行目录初始化失败: %v", err)
		return 1
	}
	wwwDir, err := extractWWW(runDir)
	if err != nil {
		log.Printf("desktop_failed: 静态资源释放失败: %v", err)
		return 1
	}
	handler, err := buildHandler(base, wwwDir, machineID)
	if err != nil {
		log.Printf("desktop_failed: 服务装配失败: %v", err)
		return 1
	}
	addr := fmt.Sprintf("127.0.0.1:%d", *portFlag)
	listener, err := net.Listen("tcp", addr)
	if err != nil {
		log.Printf("desktop_failed: 监听失败: %v", err)
		return 1
	}
	url := fmt.Sprintf("http://%s%s/", listener.Addr().String(), appPrefix)
	server := &http.Server{
		Handler: handler, ReadHeaderTimeout: 5 * time.Second, IdleTimeout: 60 * time.Second,
	}
	serveErr := make(chan error, 1)
	go func() { serveErr <- server.Serve(listener) }()

	if *selfTest {
		ok := selfCheck("http://" + listener.Addr().String())
		ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
		defer cancel()
		_ = server.Shutdown(ctx)
		if err := cleanupRunDir(runDir); err != nil {
			log.Printf("run_dir_cleanup_warn: %v", err)
		}
		if !ok {
			log.Printf("selftest FAILED")
			return 1
		}
		log.Printf("SELFTEST OK url=%s data=%s www=%s", url, base, wwwDir)
		return 0
	}

	log.Printf("desktop_ready url=%s", url)
	return runWindow(server, listener, url, runDir)
}

// runWindow 打开 WebView2 窗口并阻塞到任一退出路径触发，随后完整收尾。
func runWindow(server *http.Server, listener net.Listener, url, runDir string) int {
	shutdown := newShutdown()

	// 信号（Ctrl+C / 任务管理器「结束任务」）；TerminateProcess 强杀走启动残留回收。
	sigCh := make(chan os.Signal, 1)
	signal.Notify(sigCh, os.Interrupt, syscall.SIGTERM)
	go func() {
		select {
		case s := <-sigCh:
			shutdown.trigger("signal:" + s.String())
		case <-shutdown.ch:
		}
	}()

	// 退出端点 + 业务 handler 的包装层：只有桌面壳注册，外部进程不可达。
	guiMux := http.NewServeMux()
	guiMux.HandleFunc(quitPath, func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(http.StatusOK)
		_ = json.NewEncoder(w).Encode(map[string]any{"code": 0, "data": map[string]string{"status": "quitting"}, "message": ""})
		go shutdown.trigger("quit-button")
	})
	guiMux.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		server.Handler.ServeHTTP(w, r)
	})
	guiServer := &http.Server{Handler: guiMux, ReadHeaderTimeout: 5 * time.Second}
	guiServeErr := make(chan error, 1)
	go func() { guiServeErr <- guiServer.Serve(listener) }()

	w := webview.New(true)
	if w == nil {
		log.Printf("desktop_failed: WebView2 初始化失败（请确认系统已安装 WebView2 Runtime）")
		return 1
	}
	defer w.Destroy()
	w.SetTitle(appTitle + " " + appVersion)
	w.SetSize(1180, 800, webview.HintNone)
	// 双通道退出：JS 绑定（页面桥直接调 Go）+ HTTP 端点（兜底，路径外部不可达）。
	w.Bind("desktopQuit", func() string {
		shutdown.trigger("quit-button-js")
		return "ok"
	})
	w.Init("window.__DESKTOP__ = true;")
	w.Init(bridgeJS())
	w.Navigate(url)

	// 任一退出路径触发后销毁窗口；w.Run 的消息泵随 Destroy 结束。
	go func() {
		reason := shutdown.wait()
		log.Printf("shutdown_triggered reason=%s", reason)
		w.Dispatch(func() { w.Destroy() })
	}()

	w.Run()

	// 完整收尾：停 GUI server、停业务 server、清运行目录。绝不留后台残留。
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	_ = guiServer.Shutdown(ctx)
	ctx2, cancel2 := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel2()
	_ = server.Shutdown(ctx2)
	if err := listener.Close(); err != nil {
		log.Printf("listener_close_warn: %v", err)
	}
	if err := cleanupRunDir(runDir); err != nil {
		log.Printf("run_dir_cleanup_warn: %v", err)
	} else {
		log.Printf("run_dir_cleanup: ok")
	}
	log.Printf("desktop_stopped")
	return 0
}

// bridgeJS 在每个页面注入退出桥：任何元素带 data-desktop-quit 即触发退出；
// Alt+Esc 亦为退出快捷键。前端无需改动即可获得一致行为。
func bridgeJS() string {
	return fmt.Sprintf(`
(function () {
  if (window.__DESKTOP_BRIDGE__) return
  window.__DESKTOP_BRIDGE__ = true
  function doQuit() {
    if (window.desktopQuit) { window.desktopQuit(); return }
    fetch(%q, { method: 'POST' }).catch(function () {})
  }
  document.addEventListener('click', function (e) {
    var t = e.target && e.target.closest ? e.target.closest('[data-desktop-quit]') : null
    if (t) { e.preventDefault(); doQuit() }
  }, true)
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape' && e.altKey) { e.preventDefault(); doQuit() }
  }, true)
})()
`, quitPath)
}

// acquireSingleInstance 用命名互斥锁保证同机单实例。
func acquireSingleInstance() (func(), error) {
	h, created, err := createMutex(mutexName)
	if err != nil {
		return nil, err
	}
	if !created {
		_ = closeHandle(h)
		return nil, errors.New("already running")
	}
	return func() { _ = closeHandle(h) }, nil
}

// prepareRunDir 建立本次运行独有的临时目录；所有可再生产物都收在这里。
func prepareRunDir(base string) (string, error) {
	dir := filepath.Join(base, "run-"+time.Now().Format("20060102-150405")+"-"+randomSuffix())
	if err := os.MkdirAll(dir, 0700); err != nil {
		return "", err
	}
	return dir, nil
}

// cleanStaleRuns 清理历史 run 目录（正常退出已删，遗留即强杀残留）。
// 判据：mtime 距今超过 staleRunAge；当前实例刚建的目录不可能超过阈值。
func cleanStaleRuns(base string) (int, string) {
	entries, err := os.ReadDir(base)
	if err != nil {
		return 0, ""
	}
	stale := time.Now().Add(-staleRunAge)
	removed, warns := 0, []string{}
	for _, e := range entries {
		name := e.Name()
		if !strings.HasPrefix(name, "run-") || !e.IsDir() {
			continue
		}
		full := filepath.Join(base, name)
		fi, err := os.Stat(full)
		if err != nil || fi.ModTime().After(stale) {
			continue // 太新：可能是当前活实例，跳过
		}
		if err := os.RemoveAll(full); err != nil {
			warns = append(warns, name+": "+err.Error())
		} else {
			removed++
		}
	}
	if len(warns) > 0 {
		return removed, strings.Join(warns, "; ")
	}
	return removed, ""
}

func cleanupRunDir(dir string) error {
	return os.RemoveAll(dir)
}

func randomSuffix() string {
	raw := make([]byte, 4)
	if _, err := rand.Read(raw); err != nil {
		return fmt.Sprintf("%d", time.Now().UnixNano()%100000)
	}
	return hex.EncodeToString(raw)
}

func resolveBaseDir(override string) (string, error) {
	if s := strings.TrimSpace(override); s != "" {
		return filepath.Abs(s)
	}
	if s := strings.TrimSpace(os.Getenv("LOCALAPPDATA")); s != "" {
		return filepath.Join(s, "PromptEnhancer"), nil
	}
	if s := strings.TrimSpace(os.Getenv("APPDATA")); s != "" {
		return filepath.Join(s, "PromptEnhancer"), nil
	}
	home, err := os.UserHomeDir()
	if err != nil {
		return "", err
	}
	return filepath.Join(home, "AppData", "Local", "PromptEnhancer"), nil
}

func resolveMachineID(base, override string) (string, error) {
	if s := strings.TrimSpace(override); s != "" {
		return s, nil
	}
	p := filepath.Join(base, "machine-id")
	if b, err := os.ReadFile(p); err == nil {
		if s := strings.TrimSpace(string(b)); s != "" {
			return s, nil
		}
	} else if !errors.Is(err, os.ErrNotExist) {
		return "", err
	}
	raw := make([]byte, 32)
	if _, err := rand.Read(raw); err != nil {
		return "", err
	}
	id := hex.EncodeToString(raw)
	if err := os.WriteFile(p, []byte(id+"\n"), 0600); err != nil {
		return "", err
	}
	return id, nil
}

func embeddedHash() (string, error) {
	var names []string
	err := fs.WalkDir(embeddedWWW, "www", func(p string, d fs.DirEntry, err error) error {
		if err != nil {
			return err
		}
		if !d.IsDir() {
			names = append(names, p)
		}
		return nil
	})
	if err != nil {
		return "", err
	}
	sort.Strings(names)
	h := sha256.New()
	for _, name := range names {
		data, err := embeddedWWW.ReadFile(name)
		if err != nil {
			return "", err
		}
		_, _ = io.WriteString(h, name+"\x00")
		_, _ = h.Write(data)
		_, _ = h.Write([]byte{0})
	}
	return hex.EncodeToString(h.Sum(nil)), nil
}

// extractWWW 把内嵌前端释放到本次运行目录，内容变化时自动刷新。
// httpapi.staticFallback 基于真实目录做 Lstat 校验，必须落盘而非内存文件服务。
func extractWWW(runDir string) (string, error) {
	hash, err := embeddedHash()
	if err != nil {
		return "", err
	}
	wwwDir := filepath.Join(runDir, "www")
	stampPath := filepath.Join(runDir, "www.stamp")
	if b, err := os.ReadFile(stampPath); err == nil && strings.TrimSpace(string(b)) == hash {
		if fi, err := os.Stat(filepath.Join(wwwDir, "index.html")); err == nil && !fi.IsDir() {
			return wwwDir, nil
		}
	}
	if err := os.RemoveAll(wwwDir); err != nil {
		return "", err
	}
	if err := os.MkdirAll(wwwDir, 0755); err != nil {
		return "", err
	}
	err = fs.WalkDir(embeddedWWW, "www", func(p string, d fs.DirEntry, err error) error {
		if err != nil {
			return err
		}
		rel := strings.TrimPrefix(p, "www/")
		if rel == "" || rel == "www" {
			return nil
		}
		target := filepath.Join(wwwDir, filepath.FromSlash(rel))
		if d.IsDir() {
			return os.MkdirAll(target, 0755)
		}
		data, err := embeddedWWW.ReadFile(p)
		if err != nil {
			return err
		}
		return os.WriteFile(target, data, 0644)
	})
	if err != nil {
		return "", err
	}
	if err := os.WriteFile(stampPath, []byte(hash+"\n"), 0600); err != nil {
		return "", err
	}
	return wwwDir, nil
}

func buildHandler(dataDir, wwwDir, machineID string) (http.Handler, error) {
	cipher, err := secrets.New(machineID)
	if err != nil {
		return nil, err
	}
	modelRepo, err := store.NewModels(dataDir, cipher)
	if err != nil {
		return nil, err
	}
	sessionRepo, err := store.NewSessions(dataDir)
	if err != nil {
		return nil, err
	}
	sceneRepo, err := store.NewScenes(dataDir)
	if err != nil {
		return nil, err
	}
	groupRepo, err := store.NewGroups(dataDir)
	if err != nil {
		return nil, err
	}
	registry := provider.NewRegistry()
	models := service.NewModels(modelRepo, registry, groupRepo)
	sessions := service.NewSessions(sessionRepo)
	scenes := service.NewScenes(sceneRepo)
	groups := service.NewGroups(groupRepo, modelRepo)
	engine := enhancer.NewService(models, registry, sessionRepo, scenes)
	gen := generator.NewService(models, registry)
	return httpapi.NewRouter(httpapi.Deps{
		Models: models, Groups: groups, Scenes: scenes, Sessions: sessions,
		Enhancer: engine, Generator: gen, DevUID: desktopUID, WebDir: wwwDir,
	}), nil
}

func selfCheck(origin string) bool {
	client := &http.Client{Timeout: 5 * time.Second}
	checks := []struct {
		path     string
		contains string
	}{
		{appPrefix + "/api/v1/health", `"code":0`},
		{appPrefix + "/api/v1/models", `"code":0`},
		{appPrefix + "/api/v1/model-groups", `"code":0`},
		{appPrefix + "/", "<!doctype html"},
	}
	for _, c := range checks {
		resp, err := client.Get(origin + c.path)
		if err != nil {
			log.Printf("selftest %s: %v", c.path, err)
			return false
		}
		body, err := io.ReadAll(io.LimitReader(resp.Body, 64*1024))
		_ = resp.Body.Close()
		if err != nil || resp.StatusCode != http.StatusOK {
			log.Printf("selftest %s: status=%d err=%v", c.path, resp.StatusCode, err)
			return false
		}
		if !strings.Contains(strings.ToLower(string(body)), strings.ToLower(c.contains)) {
			log.Printf("selftest %s: 响应内容异常", c.path)
			return false
		}
		var env struct {
			Code int `json:"code"`
		}
		if strings.HasSuffix(c.path, "/health") || strings.HasSuffix(c.path, "/models") || strings.HasSuffix(c.path, "/model-groups") {
			if json.Unmarshal(body, &env) != nil || env.Code != 0 {
				log.Printf("selftest %s: 信封异常", c.path)
				return false
			}
		}
		log.Printf("selftest %s OK", c.path)
	}
	return true
}

// ---- Win32 FFI：命名互斥锁（避免为两个调用引入 cgo 或额外依赖） ----

var (
	kernel32        = syscall.NewLazyDLL("kernel32.dll")
	procCreateMutex = kernel32.NewProc("CreateMutexW")
	procCloseHandle = kernel32.NewProc("CloseHandle")
)

// acquireSingleInstance 用命名互斥锁保证同机单实例。
func createMutex(name string) (uintptr, bool, error) {
	namePtr, err := syscall.UTF16PtrFromString(name)
	if err != nil {
		return 0, false, err
	}
	const errorAlreadyExists = 183
	h, _, callErr := procCreateMutex.Call(0, 0, uintptr(unsafe.Pointer(namePtr)))
	if callErr == nil {
		return h, true, nil
	}
	if errno, ok := callErr.(syscall.Errno); ok && uintptr(errno) == errorAlreadyExists {
		return h, false, nil
	}
	return h, true, nil
}

func closeHandle(h uintptr) error {
	_, _, _ = procCloseHandle.Call(h)
	return nil
}
