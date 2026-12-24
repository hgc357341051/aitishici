package httpapi_test

import (
	"encoding/json"
	"net/http"
	"strings"
	"testing"

	"promptenhancer/internal/model"
	"promptenhancer/internal/provider"
)

// 内联拉列表 + 批量导入：新增模型未保存时即可预览上游列表并一次导入多个。
func TestInlineAvailableAndImport(t *testing.T) {
	lister := &listerFake{}
	lister.setModels([]model.UpstreamModel{
		{ID: "m-b"}, {ID: "m-a"}, {ID: "m-c"}, {ID: "m-a"},
	})
	registry := provider.NewRegistry()
	registry.Register(lister)
	srv, _ := newTestServerWithRegistry(t, registry)
	defer srv.Close()

	// 内联拉列表：无需先保存模型。
	status, data := request(t, srv, "POST", "/api/v1/models/available", "1000", map[string]any{
		"protocol": "openai_compatible", "base_url": "http://127.0.0.1:11434/v1", "api_key": "k",
	})
	if status != http.StatusOK {
		t.Fatalf("inline available status=%d body=%s", status, data)
	}
	list := upstreamListResponse(t, data)
	if !list.OK || len(list.Models) != 3 || list.Models[0].ID != "m-a" {
		t.Fatalf("inline list wrong: %+v", list)
	}

	// 缺 base_url 返回业务失败（ok=false），不是 500。
	status, data = request(t, srv, "POST", "/api/v1/models/available", "1000", map[string]any{
		"protocol": "openai_compatible", "api_key": "k",
	})
	if status != http.StatusOK {
		t.Fatalf("inline invalid status=%d", status)
	}
	list = upstreamListResponse(t, data)
	if list.OK || list.Message == "" {
		t.Fatalf("expected ok=false for invalid inline config: %+v", list)
	}

	// 批量导入：3 个模型名一次创建；第 2 个显示名与已有模型冲突时自动加后缀。
	status, data = request(t, srv, "POST", "/api/v1/models/import", "1000", map[string]any{
		"base": map[string]any{
			"protocol": "openai_compatible", "base_url": "http://127.0.0.1:11434/v1",
			"api_key": testAPIKey, "timeout_ms": 30000,
		},
		"model_names": []string{"m-a", "m-b", "m-c"},
	})
	if status != http.StatusOK {
		t.Fatalf("import status=%d body=%s", status, data)
	}
	var result model.ImportResult
	if err := json.Unmarshal(mustData(t, data), &result); err != nil {
		t.Fatal(err)
	}
	if len(result.Created) != 3 || len(result.Failed) != 0 {
		t.Fatalf("expected 3 created, got %+v", result)
	}
	// 显示名 = 模型名；三条的 model_name 各不相同。
	names := map[string]bool{}
	for _, m := range result.Created {
		if m.Name != m.ModelName {
			t.Fatalf("display name should default to model name: %+v", m)
		}
		names[m.ModelName] = true
	}
	if !names["m-a"] || !names["m-b"] || !names["m-c"] {
		t.Fatalf("missing imported models: %v", names)
	}

	// 再次导入同名：同供应商下 (base_url, model_name) 已存在 → 拒绝，不产生重复配置。
	status, data = request(t, srv, "POST", "/api/v1/models/import", "1000", map[string]any{
		"base": map[string]any{
			"protocol": "openai_compatible", "base_url": "http://127.0.0.1:11434/v1",
			"api_key": testAPIKey, "timeout_ms": 30000,
		},
		"model_names": []string{"m-a"},
	})
	if status != http.StatusConflict || !strings.Contains(string(data), "40901") {
		t.Fatalf("duplicate import should be rejected: status=%d body=%s", status, data)
	}

	// 30 个模型上限：已有 3 个，再导入 27 个填满，第 31 个必须被上限挡下。
	batch := make([]string, 27)
	for i := range batch {
		batch[i] = "cap-" + string(rune('a'+i))
	}
	status, data = request(t, srv, "POST", "/api/v1/models/import", "1000", map[string]any{
		"base": map[string]any{
			"protocol": "openai_compatible", "base_url": "http://127.0.0.1:11434/v1",
			"api_key": testAPIKey, "timeout_ms": 30000,
		},
		"model_names": batch,
	})
	if status != http.StatusOK {
		t.Fatalf("fill-to-limit status=%d body=%s", status, data)
	}
	if err := json.Unmarshal(mustData(t, data), &result); err != nil {
		t.Fatal(err)
	}
	if len(result.Created) != 27 {
		t.Fatalf("expected 27 created to reach limit, got %+v", result)
	}
	status, data = request(t, srv, "POST", "/api/v1/models/import", "1000", map[string]any{
		"base": map[string]any{
			"protocol": "openai_compatible", "base_url": "http://127.0.0.1:11434/v1",
			"api_key": testAPIKey, "timeout_ms": 30000,
		},
		"model_names": []string{"over-limit"},
	})
	if status != http.StatusConflict || !strings.Contains(string(data), "上限") {
		t.Fatalf("over-limit should be rejected: status=%d body=%s", status, data)
	}

	// 空 model_names 返回 40001。
	status, data = request(t, srv, "POST", "/api/v1/models/import", "1000", map[string]any{
		"base":        map[string]any{"protocol": "openai_compatible", "base_url": "http://x/v1", "api_key": "k"},
		"model_names": []string{},
	})
	if status != http.StatusBadRequest || !strings.Contains(string(data), "40001") {
		t.Fatalf("empty names status=%d body=%s", status, data)
	}
}

func mustData(t *testing.T, data []byte) []byte {
	t.Helper()
	var env envelope
	if err := json.Unmarshal(data, &env); err != nil || env.Code != 0 {
		t.Fatalf("bad envelope: %s err=%v", data, err)
	}
	return env.Data
}
