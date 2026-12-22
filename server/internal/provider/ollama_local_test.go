package provider

import (
	"context"
	"encoding/json"
	"net"
	"net/http"
	"net/http/httptest"
	"strconv"
	"testing"

	"promptenhancer/internal/model"
)

func TestLocalOllamaOpenAICompatPath(t *testing.T) {
	var gotPath string
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		gotPath = r.URL.Path
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(map[string]any{
			"choices": []any{
				map[string]any{"message": map[string]string{"content": "OK"}},
			},
		})
	}))
	defer srv.Close()

	base := srv.URL + "/v1"
	if err := ValidateBaseURL(base); err != nil {
		t.Fatalf("ValidateBaseURL(%q): %v", base, err)
	}
	m := model.ModelConfig{BaseURL: base, ModelName: "qwen2.5", APIKeyPlain: "ollama"}
	text, _, err := (&OpenAI{}).Complete(context.Background(), m, "sys", "user")
	t.Logf("base=%q path=%q text=%q err=%v", base, gotPath, text, err)
	if err != nil {
		t.Fatalf("Complete: %v", err)
	}
	if gotPath != "/v1/chat/completions" {
		t.Fatalf("wrong path: %q", gotPath)
	}
	if text != "OK" {
		t.Fatalf("unexpected text: %q", text)
	}
}

// 复现用户反馈：Ollama 只监听 127.0.0.1，但 base_url 填本机网卡 IP。
// 修复前 connection refused → upstream；修复后拨号回退到 127.0.0.1，请求正常完成。
func TestLocalOllamaIPFallsBackToLoopback(t *testing.T) {
	localIP := firstNonLoopbackIPv4(t)
	if localIP == "" {
		t.Skip("no non-loopback IPv4 address on this host")
	}

	ln, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatalf("listen loopback: %v", err)
	}
	var gotPath, gotHost string
	srv := &httptest.Server{
		Listener: ln,
		Config: &http.Server{Handler: http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			gotPath = r.URL.Path
			gotHost = r.Host
			w.Header().Set("Content-Type", "application/json")
			_ = json.NewEncoder(w).Encode(map[string]any{
				"choices": []any{map[string]any{"message": map[string]string{"content": "OK"}}},
			})
		})},
	}
	srv.Start()
	defer srv.Close()

	port := ln.Addr().(*net.TCPAddr).Port
	base := "http://" + net.JoinHostPort(localIP, strconv.Itoa(port)) + "/v1"
	if err := ValidateBaseURL(base); err != nil {
		t.Fatalf("ValidateBaseURL(%q): %v", base, err)
	}
	m := model.ModelConfig{BaseURL: base, ModelName: "qwen2.5", APIKeyPlain: "ollama"}
	text, _, err := (&OpenAI{}).Complete(context.Background(), m, "sys", "user")
	if err != nil {
		t.Fatalf("Complete via local IP %q: %v", base, err)
	}
	if gotPath != "/v1/chat/completions" {
		t.Fatalf("wrong path: %q", gotPath)
	}
	if text != "OK" {
		t.Fatalf("unexpected text: %q", text)
	}
	if want := net.JoinHostPort(localIP, strconv.Itoa(port)); gotHost != want {
		t.Fatalf("Host header changed: got %q want %q", gotHost, want)
	}
}

func firstNonLoopbackIPv4(t *testing.T) string {
	t.Helper()
	addrs, err := net.InterfaceAddrs()
	if err != nil {
		t.Fatalf("InterfaceAddrs: %v", err)
	}
	for _, a := range addrs {
		ipNet, ok := a.(*net.IPNet)
		if !ok {
			continue
		}
		ip := ipNet.IP.To4()
		if ip != nil && !ip.IsLoopback() && !ip.IsUnspecified() {
			return ip.String()
		}
	}
	return ""
}
