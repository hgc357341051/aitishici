// Package enhancer 组装系统提示词、校验六要素并编排 Provider 调用。
package enhancer

import (
	"strings"
	"unicode/utf8"

	"promptenhancer/internal/model"
)

// systemPromptTemplate 是 SPEC §15.1.2 的固定骨架；用户只能编辑 {{RULES}} 段。
const systemPromptTemplate = `你是「提示词结构增强器」。你的唯一任务：把用户给出的一句模糊需求，改写为一份清晰、可执行、易理解的提示词。不要替用户完成任务本身，只输出增强后的提示词。

【当前场景】{{SCENE_LABEL}}（{{SCENE_KEY}}）
【任务类型】{{TASK_LABEL}}

【输出章节】必须依次输出下列六节，顺序固定，标题逐字一致：
## ① 输入信息
## ② 目标
## ③ 上下文
## ④ 约束条件
## ⑤ 输出结构
## ⑥ 验收标准

【工作规则】
{{RULES}}

【输出格式】
- 语言：与用户原始需求一致；技术术语保留原文。
- 篇幅：六节合计 300–800 字；验收标准 3–6 条。
- 只输出上述六节 Markdown，不要前言、解释、总结，不要用代码块包裹整份输出。`

const userPromptTemplate = `原始需求：
<{{USER_INPUT}}>

请按上述规则输出六节增强后的提示词。`

// validateEnhanceInput 只校验入站请求边界；场景组合由 SceneResolver 动态校验。
func validateEnhanceInput(in model.EnhanceRequest) error {
	if utf8.RuneCountInString(in.Input) < 1 || utf8.RuneCountInString(in.Input) > 8000 {
		return model.NewError(model.CodeBadRequest, "input 长度必须在 1-8000 字符之间")
	}
	return nil
}

func normalize(in model.EnhanceRequest) model.EnhanceRequest {
	if in.Scene == "" {
		in.Scene = "general"
	}
	if in.TaskType == "" {
		in.TaskType = "general"
	}
	return in
}

// ValidateRequest 按 scenes.json 动态解析 (scene_key, task_type)，取代 v1 写死枚举。
func ValidateRequest(in model.EnhanceRequest, scenes SceneResolver, uid string) (model.ScenePrompt, error) {
	if err := validateEnhanceInput(in); err != nil {
		return model.ScenePrompt{}, err
	}
	in = normalize(in)
	return scenes.Resolve(uid, in.Scene, in.TaskType)
}

// BuildPrompt 用固定骨架 + 动态规则段组装；用户输入只出现在 user message。
// 四个占位符一次替换完成，rules 内即使残留占位符也不会被二次展开。
func BuildPrompt(in model.EnhanceRequest, scene model.ScenePrompt) (sys, user string, err error) {
	if err = validateEnhanceInput(in); err != nil {
		return "", "", err
	}
	if err = model.ValidateSceneRules(scene.Rules); err != nil {
		return "", "", err
	}
	in = normalize(in)
	label := scene.SceneLabel
	if label == "" {
		label = "通用"
	}
	taskLabel := scene.TaskLabel
	if taskLabel == "" {
		taskLabel = "通用"
	}
	// 「润色增强」：以提示词全文为骨架，仅替换场景/任务类型占位符，
	// 不注入 {{RULES}}；user message 原样发送草稿提示词。
	if model.IsPolishTask(scene.TaskType) {
		polishRules := scene.Rules
		if strings.TrimSpace(polishRules) == "" {
			polishRules = model.PolishRules
		}
		replacer := strings.NewReplacer(
			"{{SCENE_LABEL}}", label,
			"{{SCENE_KEY}}", scene.SceneKey,
			"{{TASK_LABEL}}", taskLabel,
		)
		return replacer.Replace(polishRules), in.Input, nil
	}
	// 「提示词增强」：模板以 USER INPUT: 为界拆成 system 与 user；
	// {{ 用户输入的内容 }} 一次性纯文本替换，不二次展开。
	if scene.TaskType == model.TaskTypeEnhance {
		tpl := scene.Rules
		if strings.TrimSpace(tpl) == "" {
			tpl = model.EnhanceRules
		}
		const marker = "USER INPUT:"
		head, tail := tpl, ""
		if idx := strings.Index(tpl, marker); idx >= 0 {
			head, tail = strings.TrimSpace(tpl[:idx]), strings.TrimSpace(tpl[idx:])
		}
		sys = strings.NewReplacer(
			"{{SCENE_LABEL}}", label,
			"{{SCENE_KEY}}", scene.SceneKey,
			"{{TASK_LABEL}}", taskLabel,
		).Replace(head)
		sys += "\n\nCurrent scene: " + label + " (" + scene.SceneKey + ")\nTask type: " + taskLabel
		if tail == "" {
			return sys, in.Input, nil
		}
		return sys, strings.Replace(tail, "{{ 用户输入的内容 }}", in.Input, 1), nil
	}
	rules := scene.Rules
	if strings.TrimSpace(rules) == "" {
		rules = model.DefaultRules
	}
	replacer := strings.NewReplacer(
		"{{SCENE_LABEL}}", label,
		"{{SCENE_KEY}}", scene.SceneKey,
		"{{TASK_LABEL}}", taskLabel,
		"{{RULES}}", rules,
	)
	sys = replacer.Replace(systemPromptTemplate)
	user = strings.Replace(userPromptTemplate, "{{USER_INPUT}}", in.Input, 1)
	return sys, user, nil
}

var headings = []struct {
	title string
	field func(*model.Elements) *string
}{
	{"## ① 输入信息", func(e *model.Elements) *string { return &e.InputInfo }},
	{"## ② 目标", func(e *model.Elements) *string { return &e.Goal }},
	{"## ③ 上下文", func(e *model.Elements) *string { return &e.Context }},
	{"## ④ 约束条件", func(e *model.Elements) *string { return &e.Constraints }},
	{"## ⑤ 输出结构", func(e *model.Elements) *string { return &e.OutputStructure }},
	{"## ⑥ 验收标准", func(e *model.Elements) *string { return &e.Acceptance }},
}

// ParseElements 按六个固定标题切分；任一标题缺失则全部留空但不丢弃原文。
func ParseElements(text string) (model.Elements, bool) {
	var out model.Elements
	positions := make([]int, len(headings))
	offset := 0
	for i, h := range headings {
		idx := strings.Index(text[offset:], h.title)
		if idx < 0 {
			return model.Elements{}, false
		}
		positions[i] = offset + idx
		offset = positions[i] + len(h.title)
	}
	for i, h := range headings {
		end := len(text)
		if i+1 < len(headings) {
			end = positions[i+1]
		}
		value := strings.TrimSpace(text[positions[i]+len(h.title) : end])
		*h.field(&out) = value
	}
	return out, true
}
