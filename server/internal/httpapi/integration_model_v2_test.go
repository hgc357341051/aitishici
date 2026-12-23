package httpapi_test

import (
	"bytes"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"promptenhancer/internal/model"
	"promptenhancer/internal/provider"
)

func createModelWithBody(t *testing.T, srv *httptest.Server, uid string, body map[string]any) string {
	t.Helper()
	status, data := request(t, srv, "POST", "/api/v1/models", uid, body)
	if status != http.StatusCreated {
		t.Fatalf("create model status=%d body=%s", status, data)
	}
	var env envelope
	if err := json.Unmarshal(data, &env); err != nil {
		t.Fatal(err)
	}
	var view model.ModelView
	if err := json.Unmarshal(env.Data, &view); err != nil {
		t.Fatal(err)
	}
	return view.ID
}

func modelViews(t *testing.T, srv *httptest.Server, uid string) ([]model.ModelView, []byte) {
	t.Helper()
	status, data := request(t, srv, "GET", "/api/v1/models", uid, nil)
	if status != http.StatusOK {
		t.Fatalf("list models status=%d body=%s", status, data)
	}
	var env envelope
	if err := json.Unmarshal(data, &env); err != nil {
		t.Fatal(err)
	}
	var views []model.ModelView
	if err := json.Unmarshal(env.Data, &views); err != nil {
		t.Fatal(err)
	}
	return views, data
}

func TestModelV2FieldsRoundTripAndLegacyMultimodal(t *testing.T) {
	srv, dir := newTestServer(t)
	defer srv.Close()
	id := createModelWithBody(t, srv, "1000", map[string]any{
		"name": "v2-model", "protocol": "openai_compatible",
		"base_url": "http://127.0.0.1:11434/v1", "api_key": testAPIKey, "model_name": "gpt-4o",
		"capabilities": map[string]any{
			"tools": true, "images": true, "multimodal": true,
			"thinking": true, "custom_protocol": true, "responses_api": false,
		},
		"max_input_tokens": 32768, "max_output_tokens": 8192,
	})
	views, _ := modelViews(t, srv, "1000")
	if len(views) != 1 {
		t.Fatalf("models=%d", len(views))
	}
	v := views[0]
	if v.MaxInputTokens == nil || *v.MaxInputTokens != 32768 ||
		v.MaxOutputTokens == nil || *v.MaxOutputTokens != 8192 {
		t.Fatalf("token fields lost: %+v", v)
	}
	if !v.Capabilities.Thinking || !v.Capabilities.CustomProtocol || !v.Capabilities.Multimodal {
		t.Fatalf("capabilities lost: %+v", v.Capabilities)
	}
	status, data := request(t, srv, "PATCH", "/api/v1/models/"+id, "1000", map[string]any{
		"capabilities": map[string]any{
			"tools": true, "images": true, "multimodal": true,
			"thinking": false, "custom_protocol": true, "responses_api": false,
		},
		"max_input_tokens": 131072, "max_output_tokens": 16384,
	})
	if status != http.StatusOK {
		t.Fatalf("patch status=%d body=%s", status, data)
	}
	views, _ = modelViews(t, srv, "1000")
	v = views[0]
	if v.MaxInputTokens == nil || *v.MaxInputTokens != 131072 ||
		v.MaxOutputTokens == nil || *v.MaxOutputTokens != 16384 ||
		v.Capabilities.Thinking || !v.Capabilities.Multimodal {
		t.Fatalf("patch values lost: %+v", v)
	}

	legacyDir := filepath.Join(dir, "users", "u_2000")
	if err := os.MkdirAll(legacyDir, 0700); err != nil {
		t.Fatal(err)
	}
	legacy := `{"version":1,"items":[{"id":"legacy-model","name":"legacy","protocol":"openai_compatible","base_url":"http://127.0.0.1:11434/v1","model_name":"legacy","capabilities":{"tools":false,"images":false,"multimodal":true,"responses_api":false},"custom_headers":{},"timeout_ms":30000,"created_at":"2026-12-09T00:00:00+08:00","updated_at":"2026-12-09T00:00:00+08:00"}]}`
	if err := os.WriteFile(filepath.Join(legacyDir, "models.json"), []byte(legacy), 0600); err != nil {
		t.Fatal(err)
	}
	legacyViews, legacyData := modelViews(t, srv, "2000")
	if len(legacyViews) != 1 || !legacyViews[0].Capabilities.Multimodal ||
		legacyViews[0].Capabilities.Thinking || legacyViews[0].Capabilities.CustomProtocol ||
		legacyViews[0].MaxInputTokens != nil || legacyViews[0].MaxOutputTokens != nil {
		t.Fatalf("legacy data broken: %s", legacyData)
	}
	if !bytes.Contains(legacyData, []byte(`"thinking":false`)) ||
		!bytes.Contains(legacyData, []byte(`"custom_protocol":false`)) ||
		!bytes.Contains(legacyData, []byte(`"max_input_tokens":null`)) {
		t.Fatalf("new fields missing in legacy response: %s", legacyData)
	}
}

func TestProviderRequestIgnoresNewModelFields(t *testing.T) {
	var captured []byte
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		captured, _ = io.ReadAll(r.Body)
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(map[string]any{
			"choices": []any{map[string]any{
				"message": map[string]any{"content": sixSectionText},
			}},
			"usage": map[string]int{"prompt_tokens": 10, "completion_tokens": 20},
		})
	}))
	defer upstream.Close()
	registry := provider.NewRegistry()
	srv, _ := newTestServerWithRegistry(t, registry)
	defer srv.Close()
	id := createModelWithBody(t, srv, "1000", map[string]any{
		"name": "real-provider-model", "protocol": "openai_compatible",
		"base_url": upstream.URL, "api_key": testAPIKey, "model_name": "real-model",
		"capabilities": map[string]any{
			"tools": false, "images": false, "multimodal": true,
			"thinking": true, "custom_protocol": true, "responses_api": false,
		},
		"max_input_tokens": 262144, "max_output_tokens": 65536,
	})
	status, data := request(t, srv, "POST", "/api/v1/enhance", "1000", map[string]any{
		"input": "写个排序函数", "scene": "development", "task_type": "code_generate", "model_id": id,
	})
	if status != http.StatusOK {
		t.Fatalf("enhance status=%d body=%s", status, data)
	}
	if len(captured) == 0 {
		t.Fatal("provider request was not captured")
	}
	body := string(captured)
	for _, forbidden := range []string{"max_input_tokens", "max_output_tokens", "thinking", "custom_protocol", "context_window", "262144", "65536"} {
		if strings.Contains(body, forbidden) {
			t.Fatalf("new field %q leaked into provider request: %s", forbidden, body)
		}
	}
	if !strings.Contains(body, `"max_tokens":4096`) || !strings.Contains(body, `"model":"real-model"`) {
		t.Fatalf("provider request shape changed: %s", body)
	}
}

func TestAnthropicRequestIgnoresNewModelFields(t *testing.T) {
	var captured []byte
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		captured, _ = io.ReadAll(r.Body)
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(map[string]any{
			"content": []any{map[string]any{"type": "text", "text": sixSectionText}},
			"usage":   map[string]int{"input_tokens": 10, "output_tokens": 20},
		})
	}))
	defer upstream.Close()
	registry := provider.NewRegistry()
	srv, _ := newTestServerWithRegistry(t, registry)
	defer srv.Close()
	id := createModelWithBody(t, srv, "1000", map[string]any{
		"name": "anthropic-model", "protocol": "anthropic",
		"base_url": upstream.URL, "api_key": testAPIKey, "model_name": "claude-test",
		"capabilities": map[string]any{
			"tools": false, "images": false, "multimodal": true,
			"thinking": true, "custom_protocol": true, "responses_api": false,
		},
		"max_input_tokens": 262144, "max_output_tokens": 65536,
	})
	status, data := request(t, srv, "POST", "/api/v1/enhance", "1000", map[string]any{
		"input": "写个排序函数", "scene": "development", "task_type": "code_generate", "model_id": id,
	})
	if status != http.StatusOK {
		t.Fatalf("anthropic enhance status=%d body=%s", status, data)
	}
	body := string(captured)
	if len(body) == 0 {
		t.Fatal("anthropic request was not captured")
	}
	for _, forbidden := range []string{"max_input_tokens", "max_output_tokens", "thinking", "custom_protocol", "262144", "65536"} {
		if strings.Contains(body, forbidden) {
			t.Fatalf("new field %q leaked into anthropic request: %s", forbidden, body)
		}
	}
	if !strings.Contains(body, `"max_tokens":4096`) || !strings.Contains(body, `"system"`) {
		t.Fatalf("anthropic request shape changed: %s", body)
	}
}

func TestResponsesAPIV1BranchPreserved(t *testing.T) {
	var path string
	var captured []byte
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		path = r.URL.Path
		captured, _ = io.ReadAll(r.Body)
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(map[string]any{"output_text": sixSectionText})
	}))
	defer upstream.Close()
	registry := provider.NewRegistry()
	srv, _ := newTestServerWithRegistry(t, registry)
	defer srv.Close()
	id := createModelWithBody(t, srv, "1000", map[string]any{
		"name": "responses-model", "protocol": "openai_compatible",
		"base_url": upstream.URL, "api_key": testAPIKey, "model_name": "responses-model",
		"capabilities": map[string]any{
			"tools": false, "images": false, "multimodal": false,
			"thinking": true, "custom_protocol": true, "responses_api": true,
		},
		"max_input_tokens": 262144, "max_output_tokens": 65536,
	})
	status, data := request(t, srv, "POST", "/api/v1/enhance", "1000", map[string]any{
		"input": "写个排序函数", "scene": "development", "task_type": "code_generate", "model_id": id,
	})
	if status != http.StatusOK {
		t.Fatalf("responses enhance status=%d body=%s", status, data)
	}
	if path != "/responses" {
		t.Fatalf("responses_api did not switch branch, path=%s", path)
	}
	body := string(captured)
	for _, forbidden := range []string{"max_input_tokens", "thinking", "custom_protocol", "262144", "65536"} {
		if strings.Contains(body, forbidden) {
			t.Fatalf("new field %q leaked into responses request: %s", forbidden, body)
		}
	}
	if !strings.Contains(body, `"max_output_tokens":4096`) || !strings.Contains(body, `"instructions"`) {
		t.Fatalf("v1 responses payload changed: %s", body)
	}
}
