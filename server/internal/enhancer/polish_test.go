package enhancer

import (
	"strings"
	"testing"

	"promptenhancer/internal/model"
)

func TestBuildPromptPolishUsesParagraphSkeleton(t *testing.T) {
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
	if !strings.Contains(sys, "提示词润色增强器") {
		t.Fatalf("polish skeleton missing: %s", sys)
	}
	if strings.Contains(sys, "## ① 输入信息") || strings.Contains(sys, "必须依次输出下列六节") {
		t.Fatalf("polish skeleton must not include six-section headings: %s", sys)
	}
	if !strings.Contains(sys, model.PolishRules) {
		t.Fatalf("polish rules not injected: %s", sys)
	}
	if !strings.Contains(user, in.Input) || strings.Contains(user, "请按上述规则输出六节") {
		t.Fatalf("polish user prompt wrong: %s", user)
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
	if !strings.Contains(sys, "## ① 输入信息") || strings.Contains(sys, "提示词润色增强器") {
		t.Fatalf("default six-section skeleton changed: %s", sys)
	}
}

func TestPolishResultSkipsElementParsing(t *testing.T) {
	// 段落式输出不含六节标题：ParseElements 会失败，但润色增强任务不应因此报格式不符。
	text := "请检查当前仓库和未提交改动，撤回误提交的服务端二进制文件；不要手动打包或重新提交二进制。最后核对 git status 和 diff，确认改动只包含源码或必要配置，并说明修正结果。"
	if _, ok := ParseElements(text); ok {
		t.Fatal("paragraph text unexpectedly parsed as six-section")
	}
	if !model.IsPolishTask(model.TaskTypePolish) || model.IsPolishTask("general") {
		t.Fatal("IsPolishTask classification wrong")
	}
}
