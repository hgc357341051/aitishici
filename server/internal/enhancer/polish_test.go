package enhancer

import (
	"strings"
	"testing"

	"promptenhancer/internal/model"
)

func TestBuiltinRulesHaveNoSceneOrTaskPlaceholders(t *testing.T) {
	for name, rules := range map[string]string{
		"DefaultRules": model.DefaultRules,
		"PolishRules":  model.PolishRules,
		"EnhanceRules": model.EnhanceRules,
	} {
		for _, forbidden := range []string{"{{SCENE_LABEL}}", "{{SCENE_KEY}}", "{{TASK_LABEL}}", "{{RULES}}", "{{USER_INPUT}}"} {
			if strings.Contains(rules, forbidden) {
				t.Fatalf("%s still contains forbidden placeholder %s", name, forbidden)
			}
		}
		if !strings.Contains(rules, model.UserInputMarker+"\n"+model.UserInputPlaceholder) {
			t.Fatalf("%s missing unified input section %s / %s", name, model.UserInputMarker, model.UserInputPlaceholder)
		}
	}
}

func TestBuiltinSceneSpecsCompatibility(t *testing.T) {
	specs := model.BuiltinSceneSpecs()
	if len(specs) != 9 {
		t.Fatalf("expected 9 seeds, got %d", len(specs))
	}
	seen := map[string]bool{}
	for _, s := range specs {
		key := s.SceneKey + "/" + s.TaskType
		if seen[key] {
			t.Fatalf("duplicate scene combo: %s", key)
		}
		seen[key] = true
		if s.SceneKey == "general" && s.TaskType == "general" {
			t.Fatal("general/general must be removed")
		}
		if strings.TrimSpace(s.Rules) == "" || s.Rules != model.BuiltinRulesFor(s.TaskType) {
			t.Fatalf("seed %s has inconsistent rules", key)
		}
		if !s.IsBuiltin {
			t.Fatalf("seed %s not marked builtin", key)
		}
	}
	if !seen["general/"+model.TaskTypePolish] || !seen["general/"+model.TaskTypeEnhance] ||
		!seen["development/"+model.TaskTypeEnhance] {
		t.Fatal("required polish/enhance seeds missing")
	}
}

func TestBuildPromptUnifiedTemplateSplit(t *testing.T) {
	cases := []struct {
		name     string
		taskType string
		rules    string
		sysPart  string
		userPart string
	}{
		{"polish", model.TaskTypePolish, model.PolishRules, "你是提示词编辑器", "USER INPUT:\n草稿"},
		{"enhance", model.TaskTypeEnhance, model.EnhanceRules, "You are a prompt enhancement assistant.", "USER INPUT:\n草稿\nTASK:"},
		{"default", "code_generate", model.DefaultRules, "## ① 输入信息", "USER INPUT:\n草稿"},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			in := model.EnhanceRequest{Input: "草稿", Scene: "general", TaskType: c.taskType, ModelID: "m1"}
			scene := model.ScenePrompt{
				SceneKey: "general", SceneLabel: "通用",
				TaskType: c.taskType, TaskLabel: "任务", Rules: c.rules,
			}
			sys, user, err := BuildPrompt(in, scene)
			if err != nil {
				t.Fatalf("BuildPrompt: %v", err)
			}
			wantSys := strings.TrimSpace(c.rules[:strings.Index(c.rules, model.UserInputMarker)])
			if sys != wantSys || !strings.Contains(sys, c.sysPart) {
				t.Fatalf("system prompt mismatch: %s", sys)
			}
			if !strings.HasPrefix(user, c.userPart) || strings.Contains(user, model.UserInputPlaceholder) {
				t.Fatalf("user prompt mismatch: %s", user)
			}
		})
	}
}

func TestBuildPromptEmptyRulesFallsBackToBuiltinByTaskType(t *testing.T) {
	for _, taskType := range []string{model.TaskTypePolish, model.TaskTypeEnhance, "code_generate"} {
		in := model.EnhanceRequest{Input: "草稿", Scene: "general", TaskType: taskType, ModelID: "m1"}
		scene := model.ScenePrompt{SceneKey: "general", SceneLabel: "通用", TaskType: taskType, Rules: ""}
		sys, user, err := BuildPrompt(in, scene)
		if err != nil {
			t.Fatalf("BuildPrompt(%s): %v", taskType, err)
		}
		want := model.BuiltinRulesFor(taskType)
		wantSys := strings.TrimSpace(want[:strings.Index(want, model.UserInputMarker)])
		if sys != wantSys || !strings.HasPrefix(user, "USER INPUT:\n草稿") {
			t.Fatalf("empty rules fallback wrong for %s: sys=%q user=%q", taskType, sys, user)
		}
	}
}

func TestBuildPromptCustomRulesWithoutMarker(t *testing.T) {
	in := model.EnhanceRequest{Input: "草稿", Scene: "development", TaskType: "custom", ModelID: "m1"}
	scene := model.ScenePrompt{
		SceneKey: "development", SceneLabel: "开发", TaskType: "custom", TaskLabel: "自定义",
		Rules: "请改写：" + model.UserInputPlaceholder,
	}
	sys, user, err := BuildPrompt(in, scene)
	if err != nil {
		t.Fatalf("BuildPrompt: %v", err)
	}
	if sys != "请改写：" || user != "草稿" {
		t.Fatalf("custom rules without marker: sys=%q user=%q", sys, user)
	}
}

func TestBuildPromptDoesNotExpandInputPlaceholders(t *testing.T) {
	draft := "解释 {{SCENE_LABEL}} 与 {{ 用户输入的内容 }} 的作用"
	in := model.EnhanceRequest{Input: draft, Scene: "general", TaskType: model.TaskTypeEnhance, ModelID: "m1"}
	scene := model.ScenePrompt{
		SceneKey: "general", SceneLabel: "通用",
		TaskType: model.TaskTypeEnhance, TaskLabel: "提示词增强", Rules: model.EnhanceRules,
	}
	_, user, err := BuildPrompt(in, scene)
	if err != nil {
		t.Fatalf("BuildPrompt: %v", err)
	}
	if !strings.Contains(user, "USER INPUT:\n"+draft+"\nTASK:") {
		t.Fatalf("input placeholder unexpectedly expanded: %s", user)
	}
}

func TestPlainOutputTaskClassification(t *testing.T) {
	text := "请检查当前仓库和未提交改动，撤回误提交的服务端二进制文件；不要手动打包或重新提交二进制。"
	if _, ok := ParseElements(text); ok {
		t.Fatal("paragraph text unexpectedly parsed as six-section")
	}
	if !model.IsPolishTask(model.TaskTypePolish) || model.IsPolishTask("code_generate") {
		t.Fatal("IsPolishTask classification wrong")
	}
	if !model.IsPlainOutputTask(model.TaskTypePolish) || !model.IsPlainOutputTask(model.TaskTypeEnhance) ||
		model.IsPlainOutputTask("code_generate") {
		t.Fatal("IsPlainOutputTask classification wrong")
	}
}
