package httpapi_test

import (
	"bytes"
	"context"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"sync"
	"testing"

	"promptenhancer/internal/enhancer"
	"promptenhancer/internal/generator"
	"promptenhancer/internal/httpapi"
	"promptenhancer/internal/model"
	"promptenhancer/internal/provider"
	"promptenhancer/internal/secrets"
	"promptenhancer/internal/service"
	"promptenhancer/internal/store"
)

const testAPIKey = "sk-test-abcdef123456"

const sixSectionText = "## ① 输入信息\n审查用代码\n## ② 目标\n完成代码审查\n## ③ 上下文\n审查场景\n" +
	"## ④ 约束条件\nPython 3.11\n## ⑤ 输出结构\nMarkdown 六节\n## ⑥ 验收标准\n- [ ] 可运行\n"

type fakeProvider struct {
	mu     sync.Mutex
	system string
	user   string
	model  model.ModelConfig
	text   string // 非空时覆盖默认六节文本，用于非六节输出测试
}

func (f *fakeProvider) setText(text string) {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.text = text
}

func (f *fakeProvider) output() string {
	f.mu.Lock()
	defer f.mu.Unlock()
	if f.text != "" {
		return f.text
	}
	return sixSectionText
}

func (f *fakeProvider) Protocol() string { return model.ProtocolOpenAI }

func (f *fakeProvider) TestConnection(context.Context, model.ModelConfig) model.TestResult {
	return model.TestResult{OK: true, Message: "连接正常"}
}

func (f *fakeProvider) capture(cfg model.ModelConfig, sys, user string) {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.system, f.user, f.model = sys, user, cfg
}

func (f *fakeProvider) captured() (string, model.ModelConfig) {
	f.mu.Lock()
	defer f.mu.Unlock()
	return f.system, f.model
}

func (f *fakeProvider) capturedPrompt() (string, string) {
	f.mu.Lock()
	defer f.mu.Unlock()
	return f.system, f.user
}

func (f *fakeProvider) Complete(_ context.Context, cfg model.ModelConfig, sys, user string) (string, model.Usage, error) {
	f.capture(cfg, sys, user)
	return f.output(), model.Usage{PromptTokens: 120, CompletionTokens: 380}, nil
}

func (f *fakeProvider) Stream(ctx context.Context, cfg model.ModelConfig, sys, user string) (<-chan provider.Chunk, error) {
	f.capture(cfg, sys, user)
	chunks := make(chan provider.Chunk, 4)
	runes := []rune(f.output())
	cut := len(runes) / 2
	go func() {
		defer close(chunks)
		for _, delta := range []string{string(runes[:cut]), string(runes[cut:])} {
			select {
			case chunks <- provider.Chunk{Delta: delta}:
			case <-ctx.Done():
				return
			}
		}
		provider.SetUsage(ctx, model.Usage{PromptTokens: 120, CompletionTokens: 380})
		select {
		case chunks <- provider.Chunk{Done: true}:
		case <-ctx.Done():
		}
	}()
	return chunks, nil
}

func buildTestServer(t *testing.T, registry *provider.Registry) (*httptest.Server, string) {
	t.Helper()
	dir := t.TempDir()
	cipher, err := secrets.New("integration-machine-id")
	if err != nil {
		t.Fatal(err)
	}
	modelRepo, err := store.NewModels(dir, cipher)
	if err != nil {
		t.Fatal(err)
	}
	sessionRepo, err := store.NewSessions(dir)
	if err != nil {
		t.Fatal(err)
	}
	sceneRepo, err := store.NewScenes(dir)
	if err != nil {
		t.Fatal(err)
	}
	groupRepo, err := store.NewGroups(dir)
	if err != nil {
		t.Fatal(err)
	}
	models := service.NewModels(modelRepo, registry, groupRepo)
	sessions := service.NewSessions(sessionRepo)
	scenes := service.NewScenes(sceneRepo)
	groups := service.NewGroups(groupRepo, modelRepo)
	engine := enhancer.NewService(models, registry, sessionRepo, scenes)
	gen := generator.NewService(models, registry)
	router := httpapi.NewRouter(httpapi.Deps{
		Models: models, Groups: groups, Scenes: scenes, Sessions: sessions,
		Enhancer: engine, Generator: gen,
	})
	return httptest.NewServer(router), dir
}

func newTestServer(t *testing.T) (*httptest.Server, string) {
	t.Helper()
	registry := provider.NewRegistry()
	registry.Register(&fakeProvider{})
	return buildTestServer(t, registry)
}

func newTestServerWithFake(t *testing.T) (*httptest.Server, string, *fakeProvider) {
	t.Helper()
	fake := &fakeProvider{}
	registry := provider.NewRegistry()
	registry.Register(fake)
	srv, dir := buildTestServer(t, registry)
	return srv, dir, fake
}

func newTestServerWithRegistry(t *testing.T, registry *provider.Registry) (*httptest.Server, string) {
	t.Helper()
	return buildTestServer(t, registry)
}

type envelope struct {
	Code    int             `json:"code"`
	Data    json.RawMessage `json:"data"`
	Message string          `json:"message"`
}

func request(t *testing.T, srv *httptest.Server, method, path, uid string, body any) (int, []byte) {
	t.Helper()
	var reader io.Reader
	if body != nil {
		raw, err := json.Marshal(body)
		if err != nil {
			t.Fatal(err)
		}
		reader = bytes.NewReader(raw)
	}
	req, err := http.NewRequest(method, srv.URL+path, reader)
	if err != nil {
		t.Fatal(err)
	}
	if uid != "" {
		req.Header.Set("X-Trim-Userid", uid)
	}
	resp, err := srv.Client().Do(req)
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	data, err := io.ReadAll(resp.Body)
	if err != nil {
		t.Fatal(err)
	}
	return resp.StatusCode, data
}

func createModel(t *testing.T, srv *httptest.Server, uid, name string) string {
	t.Helper()
	status, data := request(t, srv, "POST", "/api/v1/models", uid, map[string]any{
		"name": name, "protocol": "openai_compatible",
		"base_url": "http://127.0.0.1:11434/v1", "api_key": testAPIKey,
		"model_name": "fake-model",
	})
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
	if view.ID == "" {
		t.Fatal("model id is empty")
	}
	return view.ID
}

func TestMissingAndInvalidUID(t *testing.T) {
	srv, _ := newTestServer(t)
	defer srv.Close()
	for _, uid := range []string{"", "abc", "12a"} {
		status, data := request(t, srv, "GET", "/api/v1/models", uid, nil)
		if status != http.StatusUnauthorized {
			t.Fatalf("uid=%q status=%d body=%s", uid, status, data)
		}
		var env envelope
		if err := json.Unmarshal(data, &env); err != nil || env.Code != model.CodeUnauthorized {
			t.Fatalf("uid=%q envelope=%s err=%v", uid, data, err)
		}
	}
}

func TestEnhanceWithoutModel(t *testing.T) {
	srv, _ := newTestServer(t)
	defer srv.Close()
	status, data := request(t, srv, "POST", "/api/v1/enhance", "1000", map[string]any{
		"input": "帮我审查这段代码", "scene": "development", "task_type": "code_review",
	})
	if status != http.StatusUnprocessableEntity {
		t.Fatalf("status=%d body=%s", status, data)
	}
	var env envelope
	if err := json.Unmarshal(data, &env); err != nil || env.Code != model.CodeNoModel {
		t.Fatalf("envelope=%s err=%v", data, err)
	}
}
