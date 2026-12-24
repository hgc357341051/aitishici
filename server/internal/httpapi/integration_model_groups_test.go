package httpapi_test

import (
	"encoding/json"
	"net/http"
	"testing"

	"promptenhancer/internal/model"
)

func groupID(t *testing.T, data []byte) string {
	t.Helper()
	var g model.ModelGroup
	if err := json.Unmarshal(data, &g); err != nil {
		t.Fatal(err)
	}
	return g.ID
}

func envelopeData(t *testing.T, raw []byte) json.RawMessage {
	t.Helper()
	var e envelope
	if err := json.Unmarshal(raw, &e); err != nil {
		t.Fatal(err)
	}
	if e.Code != 0 {
		t.Fatalf("unexpected envelope: %s", raw)
	}
	return e.Data
}

// 分组 CRUD、归类筛选、删除分组不删模型、导入高级配置整批校验。
func TestModelGroupsCRUDAndImportBase(t *testing.T) {
	srv, _ := newTestServer(t)
	defer srv.Close()
	uid := "1000"

	status, data := request(t, srv, "POST", "/api/v1/model-groups", uid, map[string]any{"name": "生产"})
	if status != http.StatusCreated {
		t.Fatalf("create group status=%d body=%s", status, data)
	}
	gid := groupID(t, envelopeData(t, data))

	// 重名、空名、超长各返回既有错误码，不新增码。
	for _, name := range []string{"生产", "", "0123456789012345678901234567890"} {
		status, _ = request(t, srv, "POST", "/api/v1/model-groups", uid, map[string]any{"name": name})
		if status != http.StatusConflict && status != http.StatusBadRequest {
			t.Fatalf("name=%q expected 400/409, got %d", name, status)
		}
	}

	// 归类：创建时带 group_id，PATCH 可移回未分组。
	status, data = request(t, srv, "POST", "/api/v1/models", uid, map[string]any{
		"name": "模型A", "protocol": "openai_compatible", "base_url": "http://127.0.0.1:11434/v1",
		"api_key": testAPIKey, "model_name": "fake-model", "group_id": gid,
	})
	if status != http.StatusCreated {
		t.Fatalf("create model status=%d body=%s", status, data)
	}
	var created model.ModelView
	if err := json.Unmarshal(envelopeData(t, data), &created); err != nil {
		t.Fatal(err)
	}
	mid := created.ID

	status, data = request(t, srv, "GET", "/api/v1/models?group_id="+gid, uid, nil)
	if status != http.StatusOK {
		t.Fatalf("filter status=%d", status)
	}
	var views []model.ModelView
	if err := json.Unmarshal(envelopeData(t, data), &views); err != nil {
		t.Fatal(err)
	}
	if len(views) != 1 || views[0].GroupID != gid {
		t.Fatalf("group filter wrong: %+v", views)
	}
	// 空值参数专指未分组，与不传参数（全部）严格区分。
	status, data = request(t, srv, "GET", "/api/v1/models?group_id=", uid, nil)
	if err := json.Unmarshal(envelopeData(t, data), &views); err != nil {
		t.Fatal(err)
	}
	if len(views) != 0 {
		t.Fatalf("ungrouped filter should be empty: %+v", views)
	}

	// 不存在的 group_id 拒绝，避免脏归类。
	status, _ = request(t, srv, "PATCH", "/api/v1/models/"+mid, uid, map[string]any{"group_id": "no-such-group"})
	if status != http.StatusBadRequest {
		t.Fatalf("expected 400 for unknown group, got %d", status)
	}

	// 不含 api_key 的归类 PATCH 绝不能清空既有密钥（回归护栏）。
	status, data = request(t, srv, "PATCH", "/api/v1/models/"+mid, uid, map[string]any{"group_id": ""})
	if status != http.StatusOK {
		t.Fatalf("regroup status=%d body=%s", status, data)
	}
	var patched model.ModelView
	if err := json.Unmarshal(envelopeData(t, data), &patched); err != nil {
		t.Fatal(err)
	}
	if patched.APIKeyMasked == "" || patched.APIKeyMasked == "[密钥需重新录入]" {
		t.Fatalf("PATCH without api_key wiped the key: %+v", patched)
	}
	status, data = request(t, srv, "POST", "/api/v1/models/test", uid, map[string]any{"model_id": mid})
	if status != http.StatusOK {
		t.Fatalf("test after regroup status=%d body=%s", status, data)
	}
	status, data = request(t, srv, "PATCH", "/api/v1/models/"+mid, uid, map[string]any{"group_id": gid})
	if status != http.StatusOK {
		t.Fatalf("re-group status=%d body=%s", status, data)
	}

	// 导入高级配置非法 → 整批 0 条创建。
	status, data = request(t, srv, "POST", "/api/v1/models/import", uid, map[string]any{
		"base": map[string]any{
			"protocol": "openai_compatible", "base_url": "http://127.0.0.1:11434/v1",
			"api_key": testAPIKey, "timeout_ms": 10, "group_id": gid,
		},
		"model_names": []string{"m-1", "m-2"},
	})
	if status != http.StatusBadRequest {
		t.Fatalf("invalid import base status=%d body=%s", status, data)
	}
	status, data = request(t, srv, "GET", "/api/v1/models", uid, nil)
	if err := json.Unmarshal(envelopeData(t, data), &views); err != nil {
		t.Fatal(err)
	}
	if len(views) != 1 {
		t.Fatalf("invalid base must create 0 models, got %d", len(views))
	}

	// 合法导入继承 group_id 与高级配置。
	status, data = request(t, srv, "POST", "/api/v1/models/import", uid, map[string]any{
		"base": map[string]any{
			"protocol": "openai_compatible", "base_url": "http://127.0.0.1:11434/v1",
			"api_key": testAPIKey, "timeout_ms": 45000, "group_id": gid,
		},
		"model_names": []string{"m-1", "m-2"},
	})
	if status != http.StatusOK {
		t.Fatalf("import status=%d body=%s", status, data)
	}
	var result model.ImportResult
	if err := json.Unmarshal(envelopeData(t, data), &result); err != nil {
		t.Fatal(err)
	}
	if len(result.Created) != 2 {
		t.Fatalf("expected 2 created: %+v", result)
	}
	for _, m := range result.Created {
		if m.GroupID != gid || m.TimeoutMS != 45000 {
			t.Fatalf("import did not inherit base config: %+v", m)
		}
	}

	// 删除分组：模型仍在、密钥掩码不变、group_id 回落空。
	status, data = request(t, srv, "DELETE", "/api/v1/model-groups/"+gid, uid, nil)
	if status != http.StatusNoContent {
		t.Fatalf("delete group status=%d body=%s", status, data)
	}
	status, data = request(t, srv, "GET", "/api/v1/models", uid, nil)
	if err := json.Unmarshal(envelopeData(t, data), &views); err != nil {
		t.Fatal(err)
	}
	if len(views) != 3 {
		t.Fatalf("deleting group must not delete models, got %d", len(views))
	}
	for _, v := range views {
		if v.GroupID != "" || v.APIKeyMasked == "" {
			t.Fatalf("model should be ungrouped with masked key: %+v", v)
		}
	}

	status, _ = request(t, srv, "DELETE", "/api/v1/model-groups/"+gid, uid, nil)
	if status != http.StatusNotFound {
		t.Fatalf("expected 404 for missing group, got %d", status)
	}
}
