package httpapi_test

import (
	"bytes"
	"encoding/json"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"testing"

	"promptenhancer/internal/model"
)

// 排序降序与工作台显示开关：默认「开发 / 通用」、新增组合置顶、旧数据兼容。
func TestScenesSortOrderAndVisibility(t *testing.T) {
	srv, _ := newTestServer(t)
	defer srv.Close()

	list, _ := sceneList(t, srv, "1000")
	if len(list.Items) != 9 {
		t.Fatalf("expected 9 seeds, got %d", len(list.Items))
	}
	first := list.Items[0]
	if first.SceneKey != "development" || first.TaskType != model.TaskTypeEnhance || first.TaskLabel != "通用" {
		t.Fatalf("default workbench first item should be 开发/通用, got %+v", first)
	}
	if first.SortOrder != 90 || !first.ShowInWorkbench {
		t.Fatalf("default seed sort/visibility wrong: %+v", first)
	}
	for i := 1; i < len(list.Items); i++ {
		if list.Items[i].SortOrder > list.Items[i-1].SortOrder {
			t.Fatalf("items not sorted descending: %+v", list.Items)
		}
		if !list.Items[i].ShowInWorkbench {
			t.Fatalf("seed must be visible by default: %+v", list.Items[i])
		}
	}

	// 调高排序值 + 关闭显示开关：排序生效、开关独立保存。
	status, data := request(t, srv, "PATCH", "/api/v1/scenes/"+first.ID, "1000", map[string]any{
		"sort_order": 999, "show_in_workbench": false,
	})
	if status != http.StatusOK {
		t.Fatalf("patch status=%d body=%s", status, data)
	}
	var patched model.Scene
	env := mustEnvelope(t, data)
	if err := json.Unmarshal(env.Data, &patched); err != nil || patched.SortOrder != 999 || patched.ShowInWorkbench {
		t.Fatalf("patch result wrong: %s err=%v", data, err)
	}
	list, _ = sceneList(t, srv, "1000")
	if list.Items[0].ID != first.ID || list.Items[0].ShowInWorkbench {
		t.Fatalf("sort/hidden state not reflected in list: %+v", list.Items[0])
	}

	// 新增组合不传排序/开关：默认最高排序 +1 且工作台显示，立刻排在最前。
	status, data = request(t, srv, "POST", "/api/v1/scenes", "1000", map[string]any{
		"scene_key": "development", "scene_label": "开发", "task_type": "new_task",
		"task_label": "新任务", "rules": model.DefaultRules,
	})
	if status != http.StatusCreated {
		t.Fatalf("create status=%d body=%s", status, data)
	}
	var created model.Scene
	env = mustEnvelope(t, data)
	if err := json.Unmarshal(env.Data, &created); err != nil || created.SortOrder != 1000 || !created.ShowInWorkbench {
		t.Fatalf("create defaults wrong: %s err=%v", data, err)
	}
	list, _ = sceneList(t, srv, "1000")
	if list.Items[0].ID != created.ID {
		t.Fatalf("new combo should be first by sort_order: %+v", list.Items[0])
	}

	// 越界排序值返回 42208，不落盘。
	status, data = request(t, srv, "PATCH", "/api/v1/scenes/"+created.ID, "1000", map[string]any{
		"sort_order": model.SceneSortOrderMax + 1,
	})
	if status != http.StatusUnprocessableEntity || !bytes.Contains(data, []byte(`"code":42208`)) {
		t.Fatalf("out-of-range sort_order status=%d body=%s", status, data)
	}
}

// 旧版 scenes.json 没有新增字段时，排序值回落 0、显示开关回落 true，绝不隐藏老数据。
func TestScenesLegacyFieldsDefaultVisible(t *testing.T) {
	srv, dir := newTestServer(t)
	defer srv.Close()
	sceneList(t, srv, "1000") // 触发首次种子

	path := filepath.Join(dir, "users", "u_1000", "scenes.json")
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	legacy := regexp.MustCompile(`(?m)^\s*"(sort_order|show_in_workbench)":.*,\n`).ReplaceAll(raw, nil)
	if bytes.Contains(legacy, []byte("sort_order")) || bytes.Contains(legacy, []byte("show_in_workbench")) {
		t.Fatal("failed to build legacy fixture")
	}
	if err := os.WriteFile(path, legacy, 0600); err != nil {
		t.Fatal(err)
	}
	list, _ := sceneList(t, srv, "1000")
	if len(list.Items) != 9 {
		t.Fatalf("legacy file reseeded: %d items", len(list.Items))
	}
	for _, item := range list.Items {
		if item.SortOrder != 0 || !item.ShowInWorkbench {
			t.Fatalf("legacy item got wrong defaults: %+v", item)
		}
	}
}

func mustEnvelope(t *testing.T, data []byte) envelope {
	t.Helper()
	var env envelope
	if err := json.Unmarshal(data, &env); err != nil {
		t.Fatalf("bad envelope: %s err=%v", data, err)
	}
	return env
}
