// Package enhancer 组装系统提示词、校验六要素并编排 Provider 调用。
package enhancer

import (
	"strings"
	"unicode/utf8"

	"promptenhancer/internal/model"
)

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
		// general/general 内置项已移除，缺省组合指向仍存在的通用提示词增强。
		in.TaskType = model.TaskTypeEnhance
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

// BuildPrompt 以 «USER INPUT:» 为界把所有内置/自定义模板拆成 system 与 user 两段，
// 并对 {{ 用户输入的内容 }} 做一次性纯文本替换。不注入场景/任务类型占位符，
// 不做二次模板展开；用户输入只出现在 user message。
func BuildPrompt(in model.EnhanceRequest, scene model.ScenePrompt) (sys, user string, err error) {
	if err = validateEnhanceInput(in); err != nil {
		return "", "", err
	}
	if err = model.ValidateSceneRules(scene.Rules); err != nil {
		return "", "", err
	}
	in = normalize(in)
	tpl := scene.Rules
	if strings.TrimSpace(tpl) == "" {
		tpl = model.BuiltinRulesFor(scene.TaskType)
	}
	head, tail := tpl, ""
	if idx := strings.Index(tpl, model.UserInputMarker); idx >= 0 {
		head, tail = strings.TrimSpace(tpl[:idx]), strings.TrimSpace(tpl[idx:])
	}
	if tail == "" {
		// 自定义规则未使用 USER INPUT: 分段时，清掉遗留占位符，输入仍单独作 user message。
		sys = strings.Replace(head, model.UserInputPlaceholder, "", 1)
		return strings.TrimSpace(sys), in.Input, nil
	}
	return strings.TrimSpace(head), strings.Replace(tail, model.UserInputPlaceholder, in.Input, 1), nil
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
