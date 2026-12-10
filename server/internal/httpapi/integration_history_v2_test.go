package httpapi_test

import (
	"encoding/json"
	"net/http"
	"testing"

	"promptenhancer/internal/model"
)

func TestHistorySceneStringsSurviveSceneDeletion(t *testing.T) {
	srv, _ := newTestServer(t)
	defer srv.Close()
	modelID := createModel(t, srv, "1000", "历史模型")
	status, data := request(t, srv, "POST", "/api/v1/scenes", "1000", map[string]any{
		"scene_key": "custom_scene", "scene_label": "自定义场景",
		"task_type": "custom_task", "task_label": "自定义任务", "rules": model.DefaultRules,
	})
	if status != http.StatusCreated {
		t.Fatalf("create custom scene status=%d body=%s", status, data)
	}
	status, data = request(t, srv, "POST", "/api/v1/enhance", "1000", map[string]any{
		"input": "记录原始组合", "scene": "custom_scene", "task_type": "custom_task", "model_id": modelID,
	})
	if status != http.StatusOK {
		t.Fatalf("enhance status=%d body=%s", status, data)
	}
	var enhanced envelope
	if err := json.Unmarshal(data, &enhanced); err != nil {
		t.Fatal(err)
	}
	var result model.EnhanceResult
	if err := json.Unmarshal(enhanced.Data, &result); err != nil {
		t.Fatal(err)
	}
	list, _ := sceneList(t, srv, "1000")
	for _, item := range list.Items {
		status, _ = request(t, srv, "DELETE", "/api/v1/scenes/"+item.ID, "1000", nil)
		if status != http.StatusNoContent {
			t.Fatalf("delete scene status=%d", status)
		}
	}
	list, note := sceneList(t, srv, "1000")
	if len(list.Items) != 0 || !list.Fallback {
		t.Fatalf("scenes not cleared: items=%d fallback=%v note=%q", len(list.Items), list.Fallback, note)
	}
	status, data = request(t, srv, "GET", "/api/v1/sessions/"+result.ID, "1000", nil)
	if status != http.StatusOK {
		t.Fatalf("session read after deletion status=%d body=%s", status, data)
	}
	var sessionEnv envelope
	if err := json.Unmarshal(data, &sessionEnv); err != nil {
		t.Fatal(err)
	}
	var session model.Session
	if err := json.Unmarshal(sessionEnv.Data, &session); err != nil {
		t.Fatal(err)
	}
	if session.Scene != "custom_scene" || session.TaskType != "custom_task" ||
		session.Enhanced != result.Enhanced || session.Input != "记录原始组合" {
		t.Fatalf("history was rewritten: %+v", session)
	}
	status, data = request(t, srv, "GET", "/api/v1/sessions", "1000", nil)
	if status != http.StatusOK {
		t.Fatalf("session list status=%d body=%s", status, data)
	}
	var listEnv envelope
	if err := json.Unmarshal(data, &listEnv); err != nil {
		t.Fatal(err)
	}
	var page model.SessionPage
	if err := json.Unmarshal(listEnv.Data, &page); err != nil {
		t.Fatal(err)
	}
	if page.Total != 1 || len(page.Items) != 1 || page.Items[0].ID != result.ID {
		t.Fatalf("history list lost item: %+v", page)
	}
}
