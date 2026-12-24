package httpapi_test

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"

	"promptenhancer/internal/model"
)

func batchResult(t *testing.T, data []byte) model.BatchResult {
	t.Helper()
	var r model.BatchResult
	if err := json.Unmarshal(envelopeData(t, data), &r); err != nil {
		t.Fatal(err)
	}
	return r
}

func createModelNamed(t *testing.T, srv *httptest.Server, uid, name, modelName string) string {
	t.Helper()
	status, data := request(t, srv, "POST", "/api/v1/models", uid, map[string]any{
		"name": name, "protocol": "openai_compatible", "base_url": "http://127.0.0.1:11434/v1",
		"api_key": testAPIKey, "model_name": modelName,
	})
	if status != http.StatusCreated {
		t.Fatalf("create model status=%d body=%s", status, data)
	}
	var v model.ModelView
	if err := json.Unmarshal(envelopeData(t, data), &v); err != nil {
		t.Fatal(err)
	}
	return v.ID
}

// enabled 默认启用、单条 PATCH 切换、批量启用/禁用、批量归类与批量删除的部分成功语义。
func TestModelBatchOperations(t *testing.T) {
	srv, _ := newTestServer(t)
	defer srv.Close()
	uid := "1000"
	a := createModelNamed(t, srv, uid, "模型A", "fake-a")
	b := createModelNamed(t, srv, uid, "模型B", "fake-b")
	c := createModelNamed(t, srv, uid, "模型C", "fake-c")

	// 新数据默认启用；旧数据缺失字段由 View 派生为启用。
	status, data := request(t, srv, "GET", "/api/v1/models", uid, nil)
	if status != http.StatusOK {
		t.Fatalf("list status=%d", status)
	}
	var views []model.ModelView
	if err := json.Unmarshal(envelopeData(t, data), &views); err != nil {
		t.Fatal(err)
	}
	for _, v := range views {
		if !v.Enabled {
			t.Fatalf("model %s should default to enabled", v.Name)
		}
	}

	// 单条切换复用既有 PATCH，不影响密钥。
	status, data = request(t, srv, "PATCH", "/api/v1/models/"+a, uid, map[string]any{"enabled": false})
	if status != http.StatusOK {
		t.Fatalf("patch status=%d body=%s", status, data)
	}
	var one model.ModelView
	if err := json.Unmarshal(envelopeData(t, data), &one); err != nil {
		t.Fatal(err)
	}
	if one.Enabled {
		t.Fatal("single toggle should disable the model")
	}
	status, data = request(t, srv, "GET", "/api/v1/models", uid, nil)
	if err := json.Unmarshal(envelopeData(t, data), &views); err != nil {
		t.Fatal(err)
	}
	for _, v := range views {
		if v.ID == a && (v.Enabled || v.APIKeyMasked != "sk-****3456") {
			t.Fatalf("patch damaged state or key: %+v", v)
		}
	}

	// 批量启用：含不存在的 ID 时同批其他条目仍成功，明细进 failed。
	status, data = request(t, srv, "POST", "/api/v1/models/batch-status", uid,
		map[string]any{"ids": []string{a, b, "missing-id"}, "enabled": true})
	if status != http.StatusOK {
		t.Fatalf("batch status=%d body=%s", status, data)
	}
	r := batchResult(t, data)
	if r.Succeeded != 2 || len(r.Failed) != 1 || r.Failed[0].ID != "missing-id" {
		t.Fatalf("unexpected batch result: %+v", r)
	}

	// 批量禁用后再批量分组。
	status, data = request(t, srv, "POST", "/api/v1/models/batch-status", uid,
		map[string]any{"ids": []string{b, c}, "enabled": false})
	if status != http.StatusOK || batchResult(t, data).Succeeded != 2 {
		t.Fatalf("batch disable: status=%d body=%s", status, data)
	}
	status, data = request(t, srv, "GET", "/api/v1/models", uid, nil)
	if err := json.Unmarshal(envelopeData(t, data), &views); err != nil {
		t.Fatal(err)
	}
	for _, v := range views {
		if (v.ID == b || v.ID == c) && v.Enabled {
			t.Fatalf("model %s should be disabled", v.Name)
		}
	}

	status, data = request(t, srv, "POST", "/api/v1/model-groups", uid, map[string]any{"name": "生产"})
	if status != http.StatusCreated {
		t.Fatalf("create group status=%d body=%s", status, data)
	}
	gid := groupID(t, envelopeData(t, data))

	// 目标分组不存在时整批拒绝，不产生半成品。
	status, _ = request(t, srv, "POST", "/api/v1/models/batch-group", uid,
		map[string]any{"ids": []string{b}, "group_id": "no-such-group"})
	if status != http.StatusBadRequest {
		t.Fatalf("unknown group expected 400, got %d", status)
	}
	status, data = request(t, srv, "POST", "/api/v1/models/batch-group", uid,
		map[string]any{"ids": []string{b, c}, "group_id": gid})
	if status != http.StatusOK || batchResult(t, data).Succeeded != 2 {
		t.Fatalf("batch group: status=%d body=%s", status, data)
	}
	status, data = request(t, srv, "GET", "/api/v1/models?group_id="+gid, uid, nil)
	if err := json.Unmarshal(envelopeData(t, data), &views); err != nil {
		t.Fatal(err)
	}
	if len(views) != 2 {
		t.Fatalf("expected 2 models in group, got %d", len(views))
	}
	// 空串表示移回未分组。
	status, data = request(t, srv, "POST", "/api/v1/models/batch-group", uid,
		map[string]any{"ids": []string{c}, "group_id": ""})
	if status != http.StatusOK {
		t.Fatalf("ungroup status=%d body=%s", status, data)
	}

	// 参数校验：空 ids、缺字段、上限。
	for _, body := range []map[string]any{
		{"ids": []string{}},
		{"ids": []string{a}},
	} {
		path := "/api/v1/models/batch-group"
		if _, ok := body["enabled"]; ok {
			path = "/api/v1/models/batch-status"
		}
		status, _ = request(t, srv, "POST", path, uid, body)
		if status != http.StatusBadRequest {
			t.Fatalf("expected 400 for %+v, got %d", body, status)
		}
	}
	status, _ = request(t, srv, "POST", "/api/v1/models/batch-status", uid,
		map[string]any{"ids": []string{a}})
	if status != http.StatusBadRequest {
		t.Fatalf("missing enabled expected 400, got %d", status)
	}

	// 批量删除：删 2 留 1，重复 ID 只计一次；删除不可恢复但历史独立保存。
	status, data = request(t, srv, "POST", "/api/v1/models/batch-delete", uid,
		map[string]any{"ids": []string{a, b, b}})
	if status != http.StatusOK {
		t.Fatalf("batch delete status=%d body=%s", status, data)
	}
	r = batchResult(t, data)
	if r.Succeeded != 2 || len(r.Failed) != 0 {
		t.Fatalf("unexpected delete result: %+v", r)
	}
	status, data = request(t, srv, "GET", "/api/v1/models", uid, nil)
	if err := json.Unmarshal(envelopeData(t, data), &views); err != nil {
		t.Fatal(err)
	}
	if len(views) != 1 || views[0].ID != c {
		t.Fatalf("expected only model C left, got %+v", views)
	}
}

// 旧 models.json 无 enabled 字段时按启用处理，零迁移。
func TestModelViewLegacyEnabled(t *testing.T) {
	if v := (model.ModelConfig{}).View("masked"); !v.Enabled {
		t.Fatal("legacy config without enabled should be enabled")
	}
	off := false
	if v := (model.ModelConfig{Enabled: &off}).View("masked"); v.Enabled {
		t.Fatal("explicit false should be disabled")
	}
}
