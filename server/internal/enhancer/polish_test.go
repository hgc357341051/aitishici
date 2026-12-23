package enhancer

import (
	"strings"
	"testing"

	"promptenhancer/internal/model"
)

func expectedPolishSystem(label, sceneKey, taskLabel string) string {
	return strings.NewReplacer(
		"{{SCENE_LABEL}}", label,
		"{{SCENE_KEY}}", sceneKey,
		"{{TASK_LABEL}}", taskLabel,
	).Replace(model.PolishRules)
}

func TestBuildPromptPolishUsesStandalonePrompt(t *testing.T) {
	in := model.EnhanceRequest{
		Input:    "fnOS 应用包的正式服务端二进制不应该提交吧？你打包是不对的，需要撤回过滤。",
		Scene:    "general",
		TaskType: model.TaskTypePolish,
		ModelID:  "m1",
	}
	scene := model.ScenePrompt{
		SceneKey: "general", SceneLabel: "通用",
		TaskType: model.TaskTypePolish, TaskLabel: "润色增强",
		Rules: model.PolishRules,
	}
	sys, user, err := BuildPrompt(in, scene)
	if err != nil {
		t.Fatalf("BuildPrompt: %v", err)
	}
	if sys != expectedPolishSystem("通用", "general", "润色增强") {
		t.Fatalf("polish system prompt mismatch: %s", sys)
	}
	if strings.Contains(sys, "## ① 输入信息") || strings.Contains(sys, "{{RULES}}") || strings.Contains(sys, "{{SCENE_LABEL}}") {
		t.Fatalf("polish system prompt must not contain six-section headings or unreplaced placeholders: %s", sys)
	}
	if user != in.Input {
		t.Fatalf("polish user prompt must be raw draft: %q", user)
	}
}

func TestBuildPromptPolishEmptyRulesFallsBackToBuiltin(t *testing.T) {
	in := model.EnhanceRequest{Input: "草稿", Scene: "general", TaskType: model.TaskTypePolish, ModelID: "m1"}
	scene := model.ScenePrompt{SceneKey: "general", SceneLabel: "通用", TaskType: model.TaskTypePolish, TaskLabel: "润色增强", Rules: ""}
	sys, user, err := BuildPrompt(in, scene)
	if err != nil {
		t.Fatalf("BuildPrompt: %v", err)
	}
	if sys != expectedPolishSystem("通用", "general", "润色增强") || user != in.Input {
		t.Fatalf("empty polish rules fallback wrong: sys=%q user=%q", sys, user)
	}
}

func TestBuildPromptOtherTasksKeepSixSectionSkeleton(t *testing.T) {
	in := model.EnhanceRequest{Input: "写个排序函数", Scene: "general", TaskType: "general", ModelID: "m1"}
	scene := model.ScenePrompt{
		SceneKey: "general", SceneLabel: "通用", TaskType: "general", TaskLabel: "通用",
		Rules: model.DefaultRules,
	}
	sys, _, err := BuildPrompt(in, scene)
	if err != nil {
		t.Fatalf("BuildPrompt: %v", err)
	}
	if !strings.Contains(sys, "## ① 输入信息") || strings.Contains(sys, "你是提示词编辑器，不是回答问题的助手。") {
		t.Fatalf("default six-section skeleton changed: %s", sys)
	}
}

func TestPolishResultSkipsElementParsing(t *testing.T) {
	// 润色输出不含六节标题：ParseElements 会失败，但润色增强任务不应因此报格式不符。
	text := "请检查当前仓库和未提交改动，撤回误提交的服务端二进制文件；不要手动打包或重新提交二进制。最后核对 git status 和 diff，确认改动只包含源码或必要配置，并说明修正结果。"
	if _, ok := ParseElements(text); ok {
		t.Fatal("paragraph text unexpectedly parsed as six-section")
	}
	if !model.IsPolishTask(model.TaskTypePolish) || model.IsPolishTask("general") {
		t.Fatal("IsPolishTask classification wrong")
	}
	if !model.IsPlainOutputTask(model.TaskTypePolish) || !model.IsPlainOutputTask(model.TaskTypeEnhance) || model.IsPlainOutputTask("general") {
		t.Fatal("IsPlainOutputTask classification wrong")
	}
}

func TestBuildPromptEnhanceUsesEnglishTemplate(t *testing.T) {
	draft := "Please explain what this code does"
	in := model.EnhanceRequest{Input: draft, Scene: "general", TaskType: model.TaskTypeEnhance, ModelID: "m1"}
	scene := model.ScenePrompt{
		SceneKey: "general", SceneLabel: "通用",
		TaskType: model.TaskTypeEnhance, TaskLabel: "提示词增强",
		Rules: model.EnhanceRules,
	}
	sys, user, err := BuildPrompt(in, scene)
	if err != nil {
		t.Fatalf("BuildPrompt: %v", err)
	}
	if !strings.Contains(sys, "You are a prompt enhancement assistant.") ||
		!strings.Contains(sys, "Current scene: 通用 (general)") ||
		!strings.Contains(sys, "Task type: 提示词增强") ||
		strings.Contains(sys, "{{ 用户输入的内容 }}") {
		t.Fatalf("enhance system prompt wrong: %s", sys)
	}
	if !strings.HasPrefix(user, "USER INPUT:\n"+draft+"\nTASK:") ||
		!strings.Contains(user, "CRITICAL PRIORITY - LANGUAGE CONSISTENCY:") ||
		!strings.Contains(user, "GOOD OUTPUT EXAMPLE:") ||
		strings.Contains(user, "{{ 用户输入的内容 }}") {
		t.Fatalf("enhance user prompt wrong: %s", user)
	}
}

func TestBuildPromptEnhanceDoesNotExpandInputPlaceholders(t *testing.T) {
	draft := "解释 {{SCENE_LABEL}} 的作用"
	in := model.EnhanceRequest{Input: draft, Scene: "general", TaskType: model.TaskTypeEnhance, ModelID: "m1"}
	scene := model.ScenePrompt{
		SceneKey: "general", SceneLabel: "通用",
		TaskType: model.TaskTypeEnhance, TaskLabel: "提示词增强",
		Rules: model.EnhanceRules,
	}
	_, user, err := BuildPrompt(in, scene)
	if err != nil {
		t.Fatalf("BuildPrompt: %v", err)
	}
	if !strings.Contains(user, "USER INPUT:\n"+draft+"\nTASK:") {
		t.Fatalf("input placeholder unexpectedly expanded: %s", user)
	}
}
