package httpapi_test

import (
	"context"
	"encoding/json"
	"net/http"
	"strings"
	"sync"
	"testing"

	"promptenhancer/internal/model"
	"promptenhancer/internal/provider"
)

// listerFake 模拟支持模型目录的上游：按 base_url 返回固定列表或失败。
type listerFake struct {
	fakeProvider
	mu     sync.Mutex
	models []model.UpstreamModel
	err    error
	called int
}

func (f *listerFake) setModels(models []model.UpstreamModel) {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.models = models
}
func (f *listerFake) setErr(err error) {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.err = err
}
func (f *listerFake) calls() int {
	f.mu.Lock()
	defer f.mu.Unlock()
	return f.called
}

func (f *listerFake) ListModels(_ context.Context, _ model.ModelConfig) (model.UpstreamModelList, error) {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.called++
	if f.err != nil {
		return model.UpstreamModelList{}, f.err
	}
	return model.UpstreamModelList{OK: true, Models: f.models}, nil
}

// plainFake 不实现 ModelLister，用于验证「协议不支持目录」降级路径。
type plainFake struct{ fakeProvider }

func upstreamListResponse(t *testing.T, data []byte) model.UpstreamModelList {
	t.Helper()
	var env envelope
	if err := json.Unmarshal(data, &env); err != nil || env.Code != 0 {
		t.Fatalf("bad envelope: %s err=%v", data, err)
	}
	var list model.UpstreamModelList
	if err := json.Unmarshal(env.Data, &list); err != nil {
		t.Fatal(err)
	}
	return list
}

func TestModelsAvailableSuccess(t *testing.T) {
	lister := &listerFake{}
	lister.setModels([]model.UpstreamModel{
		{ID: "model-b", OwnedBy: "org"}, {ID: "model-a"}, {ID: "model-a"}, {ID: ""},
	})
	registry := provider.NewRegistry()
	registry.Register(lister)
	srv, _ := newTestServerWithRegistry(t, registry)
	defer srv.Close()
	id := createModel(t, srv, "1000", "测试模型")

	status, data := request(t, srv, "GET", "/api/v1/models/available/"+id, "1000", nil)
	if status != http.StatusOK {
		t.Fatalf("status=%d body=%s", status, data)
	}
	list := upstreamListResponse(t, data)
	if !list.OK || len(list.Models) != 2 {
		t.Fatalf("expected 2 deduped models, got %+v", list)
	}
	// 去重 + ID 升序，展示序确定。
	if list.Models[0].ID != "model-a" || list.Models[1].ID != "model-b" {
		t.Fatalf("unexpected order: %+v", list.Models)
	}
	if lister.calls() != 1 {
		t.Fatalf("expected 1 upstream call, got %d", lister.calls())
	}
}

func TestModelsAvailableUpstreamFailureIsBusinessResult(t *testing.T) {
	lister := &listerFake{}
	lister.setErr(provider.ErrUnknownProtocol)
	registry := provider.NewRegistry()
	registry.Register(lister)
	srv, _ := newTestServerWithRegistry(t, registry)
	defer srv.Close()
	id := createModel(t, srv, "1000", "测试模型")

	status, data := request(t, srv, "GET", "/api/v1/models/available/"+id, "1000", nil)
	if status != http.StatusOK {
		t.Fatalf("upstream failure must stay 200, got %d body=%s", status, data)
	}
	list := upstreamListResponse(t, data)
	if list.OK || len(list.Models) != 0 || list.Message == "" {
		t.Fatalf("expected ok=false with message, got %+v", list)
	}
}

func TestModelsAvailableUnsupportedProtocol(t *testing.T) {
	registry := provider.NewRegistry()
	registry.Register(&plainFake{})
	srv, _ := newTestServerWithRegistry(t, registry)
	defer srv.Close()
	id := createModel(t, srv, "1000", "测试模型")

	status, data := request(t, srv, "GET", "/api/v1/models/available/"+id, "1000", nil)
	if status != http.StatusOK {
		t.Fatalf("status=%d body=%s", status, data)
	}
	list := upstreamListResponse(t, data)
	if list.OK || list.Message != "该协议暂不支持获取模型列表" {
		t.Fatalf("expected unsupported-protocol fallback, got %+v", list)
	}
}

func TestModelsAvailableEmptyListHasHint(t *testing.T) {
	lister := &listerFake{}
	lister.setModels(nil)
	registry := provider.NewRegistry()
	registry.Register(lister)
	srv, _ := newTestServerWithRegistry(t, registry)
	defer srv.Close()
	id := createModel(t, srv, "1000", "测试模型")

	status, data := request(t, srv, "GET", "/api/v1/models/available/"+id, "1000", nil)
	if status != http.StatusOK {
		t.Fatalf("status=%d body=%s", status, data)
	}
	list := upstreamListResponse(t, data)
	if !list.OK || len(list.Models) != 0 || list.Message == "" {
		t.Fatalf("expected ok=true empty with hint, got %+v", list)
	}
}

func TestModelsAvailableNotFoundAndUnauth(t *testing.T) {
	srv, _ := newTestServer(t)
	defer srv.Close()
	status, data := request(t, srv, "GET", "/api/v1/models/available/not-exist-id", "1000", nil)
	if status != http.StatusNotFound || !jsonContains(data, "40401") {
		t.Fatalf("missing model status=%d body=%s", status, data)
	}
	status, _ = request(t, srv, "GET", "/api/v1/models/available/x", "", nil)
	if status != http.StatusUnauthorized {
		t.Fatalf("missing uid status=%d", status)
	}
}

func jsonContains(data []byte, substr string) bool {
	return strings.Contains(string(data), substr)
}

// 鉴权失败必须给可操作提示：用户填入有效 Key 重试即可，不必先保存或重装。
func TestCatalogAuthFailureGivesActionableHint(t *testing.T) {
	lister := &listerFake{}
	lister.setErr(&provider.ProviderError{Kind: "auth", Message: "上游鉴权失败"})
	registry := provider.NewRegistry()
	registry.Register(lister)
	srv, _ := newTestServerWithRegistry(t, registry)
	defer srv.Close()
	id := createModel(t, srv, "1000", "测试模型")

	// 内联端点：新增态 / 编辑态填入新 Key 后重试走这条路径。
	status, data := request(t, srv, "POST", "/api/v1/models/available", "1000", map[string]any{
		"protocol": "openai_compatible", "base_url": "http://x/v1", "api_key": "k",
	})
	if status != http.StatusOK {
		t.Fatalf("inline auth failure must stay 200, got %d body=%s", status, data)
	}
	list := upstreamListResponse(t, data)
	if list.OK || !strings.Contains(list.Message, "重新录入有效密钥") {
		t.Fatalf("expected actionable auth hint, got %+v", list)
	}

	// GET 端点：留空保持原密钥时同样给可操作提示，不回显上游正文。
	status, data = request(t, srv, "GET", "/api/v1/models/available/"+id, "1000", nil)
	if status != http.StatusOK {
		t.Fatalf("status=%d body=%s", status, data)
	}
	list = upstreamListResponse(t, data)
	if list.OK || !strings.Contains(list.Message, "重新录入有效密钥") || strings.Contains(list.Message, "sk-") {
		t.Fatalf("expected safe actionable auth hint, got %+v", list)
	}
}
