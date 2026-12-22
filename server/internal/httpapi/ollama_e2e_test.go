package httpapi_test

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"

	"promptenhancer/internal/provider"
)

// 用真实 OpenAI provider（非 fake）走完整 HTTP API，复现用户"测试连接"场景。
func TestOllamaTestConnectionEndToEnd(t *testing.T) {
	var gotMethod, gotPath, gotAuth string
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		gotMethod, gotPath, gotAuth = r.Method, r.URL.Path, r.Header.Get("Authorization")
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(map[string]any{
			"choices": []any{map[string]any{"message": map[string]string{"content": "OK"}}},
		})
	}))
	defer upstream.Close()

	registry := provider.NewRegistry() // 真实 provider
	srv, _ := newTestServerWithRegistry(t, registry)
	defer srv.Close()

	status, body := request(t, srv, "POST", "/api/v1/models/test", "1000", map[string]any{
		"protocol": "openai_compatible",
		"base_url": upstream.URL + "/v1",
		"api_key":  "ollama",
		"model_name": "qwen2.5",
	})
	if status != http.StatusOK {
		t.Fatalf("status=%d body=%s", status, body)
	}
	var out struct {
		Code int `json:"code"`
		Data struct {
			OK      bool   `json:"ok"`
			Reason  string `json:"reason"`
			Message string `json:"message"`
		} `json:"data"`
	}
	if err := json.Unmarshal([]byte(body), &out); err != nil {
		t.Fatalf("decode response: %v; body=%s", err, body)
	}
	if out.Code != 0 || !out.Data.OK {
		t.Fatalf("test connection failed: code=%d data=%+v body=%s", out.Code, out.Data, body)
	}
	if gotMethod != "POST" || gotPath != "/v1/chat/completions" {
		t.Fatalf("upstream request: method=%s path=%s", gotMethod, gotPath)
	}
	if gotAuth != "Bearer ollama" {
		t.Fatalf("unexpected auth header: %q", gotAuth)
	}
}
