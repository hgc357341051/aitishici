package generator

import (
	"encoding/json"
	"regexp"
	"strings"
	"unicode/utf8"

	"promptenhancer/internal/model"
)

// sceneKeyPattern 与 SPEC §15 的 key/task_type 约束一致。
var sceneKeyPattern = regexp.MustCompile(`^[a-z][a-z0-9_]{1,63}$`)

// invalidGeneration 是生成结果不合要求的唯一失败码，禁止静默兜底或编造字段。
func invalidGeneration() error {
	return model.NewError(model.CodeGenerateInvalid, "生成结果不符合要求")
}

// stripFence 剥掉可选的 ```json / ``` Markdown 围栏，返回内部文本。
// 没有围栏时原样返回（去首尾空白）。
func stripFence(s string) string {
	s = strings.TrimSpace(s)
	if !strings.HasPrefix(s, "```") {
		return s
	}
	nl := strings.IndexByte(s, '\n')
	if nl < 0 {
		return ""
	}
	s = s[nl+1:]
	if end := strings.LastIndex(s, "```"); end >= 0 {
		s = s[:end]
	}
	return strings.TrimSpace(s)
}

// extractJSONObject 从第一个 '{' 起解码一个完整 JSON 值，取最外层对象，
// 自动忽略围栏外的解释文字或尾部多余内容。
func extractJSONObject(s string) (json.RawMessage, error) {
	start := strings.IndexByte(s, '{')
	if start < 0 {
		return nil, invalidGeneration()
	}
	dec := json.NewDecoder(strings.NewReader(s[start:]))
	var raw json.RawMessage
	if err := dec.Decode(&raw); err != nil {
		return nil, invalidGeneration()
	}
	if len(raw) == 0 || raw[0] != '{' {
		return nil, invalidGeneration()
	}
	return raw, nil
}

// wireScene 用指针区分字段缺失；非字符串类型会在 Unmarshal 阶段失败。
type wireScene struct {
	SceneKey   *string `json:"scene_key"`
	SceneLabel *string `json:"scene_label"`
	TaskType   *string `json:"task_type"`
	TaskLabel  *string `json:"task_label"`
	Rules      *string `json:"rules"`
}

// parseSceneGeneration 严格校验模型输出：围栏包裹可容忍，字段缺失/非法一律 42209。
func parseSceneGeneration(text string) (model.SceneGeneration, error) {
	var out model.SceneGeneration
	raw, err := extractJSONObject(stripFence(text))
	if err != nil {
		return out, err
	}
	var wire wireScene
	if err = json.Unmarshal(raw, &wire); err != nil {
		return out, invalidGeneration()
	}
	if wire.SceneKey == nil || wire.SceneLabel == nil || wire.TaskType == nil ||
		wire.TaskLabel == nil || wire.Rules == nil {
		return out, invalidGeneration()
	}
	if !sceneKeyPattern.MatchString(*wire.SceneKey) || !sceneKeyPattern.MatchString(*wire.TaskType) {
		return out, invalidGeneration()
	}
	if !validLabel(*wire.SceneLabel) || !validLabel(*wire.TaskLabel) {
		return out, invalidGeneration()
	}
	out = model.SceneGeneration{
		SceneKey: *wire.SceneKey, SceneLabel: *wire.SceneLabel,
		TaskType: *wire.TaskType, TaskLabel: *wire.TaskLabel, Rules: *wire.Rules,
	}
	return out, nil
}

func validLabel(s string) bool {
	n := utf8.RuneCountInString(s)
	return n >= 1 && n <= 30
}
