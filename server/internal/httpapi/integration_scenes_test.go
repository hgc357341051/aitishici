package httpapi_test

import (
	"bytes"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"promptenhancer/internal/model"
	"promptenhancer/internal/store"
)

func sceneList(t *testing.T, srv *httptest.Server, uid string) (model.SceneList, string) {
	t.Helper()
	status, data := request(t, srv, "GET", "/api/v1/scenes", uid, nil)
	if status != http.StatusOK {
		t.Fatalf("list scenes status=%d body=%s", status, data)
	}
	var env envelope
	if err := json.Unmarshal(data, &env); err != nil {
		t.Fatal(err)
	}
	var list model.SceneList
	if err := json.Unmarshal(env.Data, &list); err != nil {
		t.Fatal(err)
	}
	return list, env.Message
}

func findScene(list model.SceneList, key, task string) model.Scene {
	for _, item := range list.Items {
		if item.SceneKey == key && item.TaskType == task {
			return item
		}
	}
	return model.Scene{}
}

func TestScenesSeedOnceAndNoReseed(t *testing.T) {
	srv, dir := newTestServer(t)
	defer srv.Close()
	list, note := sceneList(t, srv, "1000")
	if len(list.Items) != 9 || !list.Fallback || note == "" {
		t.Fatalf("first list items=%d fallback=%v note=%q", len(list.Items), list.Fallback, note)
	}
	for _, item := range list.Items {
		wantRules := model.DefaultRules
		switch item.TaskType {
		case model.TaskTypePolish:
			wantRules = model.PolishRules
		case model.TaskTypeEnhance:
			wantRules = model.EnhanceRules
		}
		if !item.IsBuiltin || item.Rules != wantRules {
			t.Fatalf("seed item invalid: %+v", item)
		}
	}
	polish := findScene(list, "general", model.TaskTypePolish)
	if polish.ID == "" || polish.TaskLabel != "润色增强" {
		t.Fatalf("prompt_polish seed missing: %+v", polish)
	}
	enhance := findScene(list, "general", model.TaskTypeEnhance)
	if enhance.ID == "" || enhance.TaskLabel != "提示词增强" {
		t.Fatalf("prompt_enhance seed missing: %+v", enhance)
	}
	devGeneral := findScene(list, "development", model.TaskTypeEnhance)
	if devGeneral.ID == "" || devGeneral.TaskLabel != "通用" {
		t.Fatalf("development/prompt_enhance 通用 seed missing: %+v", devGeneral)
	}
	if findScene(list, "general", "general").ID != "" {
		t.Fatal("general/general must not be seeded")
	}
	path := filepath.Join(dir, "users", "u_1000", "scenes.json")
	if err := os.WriteFile(path, []byte(`{"version":1,"items":[]}`), 0600); err != nil {
		t.Fatal(err)
	}
	list, note = sceneList(t, srv, "1000")
	if len(list.Items) != 0 || !list.Fallback || !strings.Contains(note, "为空") {
		t.Fatalf("empty list items=%d fallback=%v note=%q", len(list.Items), list.Fallback, note)
	}
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	var file store.ScenesFile
	if err = json.Unmarshal(raw, &file); err != nil || len(file.Items) != 0 {
		t.Fatalf("empty scenes.json was reseeded: %s err=%v", raw, err)
	}
	other, _ := sceneList(t, srv, "2000")
	if len(other.Items) != 9 {
		t.Fatalf("uid isolation failed: other user got %d items", len(other.Items))
	}
}

func TestScenesConflictAndRulesValidation(t *testing.T) {
	srv, _ := newTestServer(t)
	defer srv.Close()
	status, data := request(t, srv, "POST", "/api/v1/scenes", "1000", map[string]any{
		"scene_key": "development", "scene_label": "开发", "task_type": "code_review",
		"task_label": "代码审查", "rules": model.DefaultRules,
	})
	if status != http.StatusConflict || !bytes.Contains(data, []byte(`"code":40902`)) {
		t.Fatalf("duplicate status=%d body=%s", status, data)
	}
	// 规则格式已解禁：## ① 标题字面量与 {{ 占位符现在允许，只保留 8000 字符资源上限。
	// 解禁的正向证据见 integration_generate_test.go 的 TestGenerateRulesUnlockedFormatCanSave。
	for _, bad := range []string{strings.Repeat("x", 8001)} {
		status, data = request(t, srv, "POST", "/api/v1/scenes", "1000", map[string]any{
			"scene_key": "custom_scene", "scene_label": "自定义", "task_type": "custom_task",
			"task_label": "自定义", "rules": bad,
		})
		if status != http.StatusUnprocessableEntity || !bytes.Contains(data, []byte(`"code":42208`)) {
			t.Fatalf("bad rules status=%d body=%s", status, data)
		}
	}
	status, data = request(t, srv, "POST", "/api/v1/scenes", "1000", map[string]any{
		"scene_key": "custom_scene", "scene_label": "自定义", "task_type": "custom_task",
		"task_label": "自定义", "rules": "自定义规则：输出需含 XYZ 标记。",
	})
	if status != http.StatusCreated {
		t.Fatalf("create status=%d body=%s", status, data)
	}
	var created envelope
	if err := json.Unmarshal(data, &created); err != nil {
		t.Fatal(err)
	}
	var item model.Scene
	if err := json.Unmarshal(created.Data, &item); err != nil {
		t.Fatal(err)
	}
	if item.IsBuiltin || item.ID == "" {
		t.Fatalf("new scene should not be builtin: %+v", item)
	}
	status, data = request(t, srv, "PATCH", "/api/v1/scenes/"+item.ID, "1000", map[string]any{
		"scene_key": "development", "task_type": "code_review",
	})
	if status != http.StatusConflict || !bytes.Contains(data, []byte(`"code":40902`)) {
		t.Fatalf("patch conflict status=%d body=%s", status, data)
	}
	status, data = request(t, srv, "PATCH", "/api/v1/scenes/"+item.ID, "1000", map[string]any{
		"scene_key": "Bad_Key",
	})
	if status != http.StatusUnprocessableEntity || !bytes.Contains(data, []byte(`"code":42208`)) {
		t.Fatalf("invalid key status=%d body=%s", status, data)
	}
}

func TestScenesCrossUIDAndDeleteBuiltin(t *testing.T) {
	srv, _ := newTestServer(t)
	defer srv.Close()
	list, _ := sceneList(t, srv, "1000")
	target := findScene(list, "development", "code_review")
	if target.ID == "" {
		t.Fatal("builtin code_review not seeded")
	}
	status, _ := request(t, srv, "GET", "/api/v1/scenes/"+target.ID, "2000", nil)
	if status != http.StatusNotFound {
		t.Fatalf("cross uid status=%d", status)
	}
	status, data := request(t, srv, "DELETE", "/api/v1/scenes/"+target.ID, "1000", nil)
	if status != http.StatusNoContent {
		t.Fatalf("delete status=%d body=%s", status, data)
	}
	list, _ = sceneList(t, srv, "1000")
	if findScene(list, "development", "code_review").ID != "" {
		t.Fatal("deleted builtin reappeared")
	}
	modelID := createModel(t, srv, "1000", "审查模型")
	status, data = request(t, srv, "POST", "/api/v1/enhance", "1000", map[string]any{
		"input": "审查这段代码", "scene": "development", "task_type": "code_review", "model_id": modelID,
	})
	if status != http.StatusBadRequest || !bytes.Contains(data, []byte(`"code":42207`)) {
		t.Fatalf("deleted combo status=%d body=%s", status, data)
	}
}

func TestScenesFallbackAndDynamicPrompt(t *testing.T) {
	srv, dir, fake := newTestServerWithFake(t)
	defer srv.Close()
	modelID := createModel(t, srv, "1000", "动态模型")
	list, _ := sceneList(t, srv, "1000")
	if findScene(list, "general", "general").ID != "" {
		t.Fatal("general/general must not be seeded")
	}
	code := findScene(list, "development", "code_generate")
	if code.ID == "" {
		t.Fatal("development/code_generate not seeded")
	}
	customRules := "自定义规则：必须在目标节写入 XYZ 标记。\n## ① 输入信息\nUSER INPUT:\n{{ 用户输入的内容 }}"
	status, data := request(t, srv, "PATCH", "/api/v1/scenes/"+code.ID, "1000", map[string]any{
		"rules": customRules,
	})
	if status != http.StatusOK {
		t.Fatalf("patch rules status=%d body=%s", status, data)
	}
	status, data = request(t, srv, "POST", "/api/v1/enhance", "1000", map[string]any{
		"input": "写个排序函数", "scene": "development", "task_type": "code_generate", "model_id": modelID,
	})
	if status != http.StatusOK {
		t.Fatalf("enhance status=%d body=%s", status, data)
	}
	system, user := fake.capturedPrompt()
	if !strings.Contains(system, "自定义规则：必须在目标节写入 XYZ 标记。") ||
		!strings.Contains(system, "## ① 输入信息") || user != "USER INPUT:\n写个排序函数" {
		t.Fatalf("custom rules or template split missing: system=%s user=%s", system, user)
	}
	status, _ = request(t, srv, "PATCH", "/api/v1/scenes/"+code.ID, "1000", map[string]any{"rules": ""})
	if status != http.StatusOK {
		t.Fatalf("clear rules status=%d", status)
	}
	_, note := sceneList(t, srv, "1000")
	if !strings.Contains(note, "空白") {
		t.Fatalf("blank rules should raise fallback note: %q", note)
	}
	status, _ = request(t, srv, "POST", "/api/v1/enhance", "1000", map[string]any{
		"input": "写个排序函数", "scene": "development", "task_type": "code_generate", "model_id": modelID,
	})
	if status != http.StatusOK {
		t.Fatalf("blank rules enhance status=%d", status)
	}
	system, _ = fake.captured()
	if !strings.Contains(system, model.DefaultRules[:30]) || strings.Contains(system, "XYZ 标记") {
		t.Fatalf("default rules not applied: %s", system)
	}
	list, _ = sceneList(t, srv, "1000")
	for _, item := range list.Items {
		status, _ = request(t, srv, "DELETE", "/api/v1/scenes/"+item.ID, "1000", nil)
		if status != http.StatusNoContent {
			t.Fatalf("delete all status=%d", status)
		}
	}
	list, note = sceneList(t, srv, "1000")
	if len(list.Items) != 0 || !list.Fallback || !strings.Contains(note, "为空") {
		t.Fatalf("empty scenes fallback failed: items=%d fallback=%v note=%q", len(list.Items), list.Fallback, note)
	}
	status, data = request(t, srv, "POST", "/api/v1/enhance", "1000", map[string]any{
		"input": "任意组合", "scene": "custom_scene", "task_type": "custom_task", "model_id": modelID,
	})
	if status != http.StatusOK {
		t.Fatalf("fallback enhance status=%d body=%s", status, data)
	}
	system, _ = fake.captured()
	if !strings.Contains(system, model.DefaultRules[:30]) {
		t.Fatalf("fallback system missing default rules: %s", system)
	}
	if err := os.WriteFile(filepath.Join(dir, "users", "u_1000", "scenes.json"), []byte("{broken"), 0600); err != nil {
		t.Fatal(err)
	}
	list, note = sceneList(t, srv, "1000")
	if !list.Fallback || !strings.Contains(note, "损坏") {
		t.Fatalf("corrupt file fallback failed: fallback=%v note=%q", list.Fallback, note)
	}
	status, data = request(t, srv, "POST", "/api/v1/enhance", "1000", map[string]any{
		"input": "损坏兜底", "scene": "anything", "task_type": "anything", "model_id": modelID,
	})
	if status != http.StatusOK {
		t.Fatalf("corrupt fallback enhance status=%d body=%s", status, data)
	}
}

func TestPolishEnhanceUsesParagraphSkeletonAndNoFormatNotice(t *testing.T) {
	srv, _, fake := newTestServerWithFake(t)
	defer srv.Close()
	paragraph := "请检查当前仓库和未提交改动，撤回误提交的服务端二进制文件；不要手动打包或重新提交二进制。最后核对 git status 和 diff，确认改动只包含源码或必要配置，并说明修正结果。"
	fake.setText(paragraph)
	modelID := createModel(t, srv, "1000", "润色模型")
	status, data := request(t, srv, "POST", "/api/v1/enhance", "1000", map[string]any{
		"input": "fnOS 应用包的正式服务端二进制不应该提交吧？你打包是不对的，需要撤回过滤。",
		"scene": "general", "task_type": model.TaskTypePolish, "model_id": modelID,
	})
	if status != http.StatusOK {
		t.Fatalf("polish enhance status=%d body=%s", status, data)
	}
	var env envelope
	if err := json.Unmarshal(data, &env); err != nil {
		t.Fatal(err)
	}
	if env.Message != "" {
		t.Fatalf("paragraph output must not raise format notice: %q", env.Message)
	}
	var result model.EnhanceResult
	if err := json.Unmarshal(env.Data, &result); err != nil {
		t.Fatal(err)
	}
	if result.Enhanced != paragraph {
		t.Fatalf("enhanced text mismatch: %q", result.Enhanced)
	}
	if result.Elements != (model.Elements{}) {
		t.Fatalf("elements should be empty for polish: %+v", result.Elements)
	}
	sys, user := fake.capturedPrompt()
	wantSys := strings.TrimSpace(model.PolishRules[:strings.Index(model.PolishRules, model.UserInputMarker)])
	if sys != wantSys || !strings.Contains(user, "USER INPUT:\nfnOS 应用包的正式服务端二进制不应该提交吧？") ||
		strings.Contains(sys, "{{") || strings.Contains(user, model.UserInputPlaceholder) {
		t.Fatalf("polish prompt not properly rendered: sys=%s user=%s", sys, user)
	}
}

func TestPromptEnhanceUsesEnglishTemplateAndNoFormatNotice(t *testing.T) {
	srv, _, fake := newTestServerWithFake(t)
	defer srv.Close()
	enhanced := "Explain what this code does, including its main purpose, key control flow, and any important edge cases."
	fake.setText(enhanced)
	modelID := createModel(t, srv, "1000", "增强模型")
	status, data := request(t, srv, "POST", "/api/v1/enhance", "1000", map[string]any{
		"input": "Please explain what this code does",
		"scene": "general", "task_type": model.TaskTypeEnhance, "model_id": modelID,
	})
	if status != http.StatusOK {
		t.Fatalf("prompt_enhance status=%d body=%s", status, data)
	}
	var env envelope
	if err := json.Unmarshal(data, &env); err != nil {
		t.Fatal(err)
	}
	if env.Message != "" {
		t.Fatalf("prompt_enhance must not raise format notice: %q", env.Message)
	}
	var result model.EnhanceResult
	if err := json.Unmarshal(env.Data, &result); err != nil {
		t.Fatal(err)
	}
	if result.Enhanced != enhanced || result.Elements != (model.Elements{}) {
		t.Fatalf("unexpected result: %+v", result)
	}
	sys, user := fake.capturedPrompt()
	wantSys := strings.TrimSpace(model.EnhanceRules[:strings.Index(model.EnhanceRules, model.UserInputMarker)])
	if sys != wantSys || !strings.Contains(user, "USER INPUT:\nPlease explain what this code does\nTASK:") ||
		strings.Contains(sys, "{{ 用户输入的内容 }}") || strings.Contains(user, model.UserInputPlaceholder) {
		t.Fatalf("prompt_enhance prompt wrong: sys=%s user=%s", sys, user)
	}
}
