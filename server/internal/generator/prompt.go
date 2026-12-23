// Package generator 编排「AI 生成场景/任务组合」与「AI 生成工作规则」两个动作端点。
// 与 enhancer 的区别：生成结果不写会话、不做六要素解析、不套固定骨架。
package generator

import (
	"strings"

	"promptenhancer/internal/model"
)

// sceneSystemPrompt 要求模型只输出一个严格 JSON 对象，不要 Markdown 围栏。
// rules 由服务端按 task_type 填充内置 Rules，不依赖模型或外部规则输入。
const sceneSystemPrompt = `你是一个提示词场景配置生成器。你的唯一任务：根据用户的需求描述，推断出一个匹配的场景/任务组合。

只输出一个 JSON 对象，不要输出任何解释、前后缀或 Markdown 代码块围栏。JSON 必须且只包含以下五个字段：
- scene_key：小写字母开头，仅含小写字母、数字、下划线，长度 2-64，例如 development、code_review。
- scene_label：场景的中文短名称，长度 1-30 个字符。
- task_type：小写字母开头，仅含小写字母、数字、下划线，长度 2-64，例如 code_generate、prompt_enhance。
- task_label：任务的中文短名称，长度 1-30 个字符。
- rules：固定输出空字符串 ""，工作规则由服务端按 task_type 自动配置内置 Rules，不要自行编写或依赖外部规则。

字段名固定为 scene_key、scene_label、task_type、task_label、rules，一个都不能少。`

// rulesSystemPrompt 明确解禁格式：不套六要素、不预设格式、内容由描述决定。
const rulesSystemPrompt = `你是一个提示词工作规则生成器。根据用户对需求的描述，生成一段用于指导 AI 完成任务的工作规则。

严格要求：
- 不套六要素：不要套用「输入信息/目标/上下文/约束条件/输出结构/验收标准」六要素或任何固定分节模板。
- 不预设格式：不要预设标题、编号、列表格式或章节结构，格式完全由用户需求决定。
- 内容完全由用户描述决定：用户描述里没有的要求不要凭空添加，用户提到的要点要覆盖。
- 只输出规则纯文本本身，不要输出解释、前后缀或 Markdown 代码块围栏。`

func sceneUserPrompt(desc string) string {
	return "用户需求描述：\n" + strings.TrimSpace(desc) + "\n\n请据此输出场景/任务组合的 JSON 对象。"
}

func rulesUserPrompt(in model.GenerateRulesRequest) string {
	var b strings.Builder
	b.WriteString("用户需求描述：\n")
	b.WriteString(strings.TrimSpace(in.Description))
	if ctx := contextLines(in); ctx != "" {
		b.WriteString("\n\n可选上下文（仅供参考，不强制套用）：\n")
		b.WriteString(ctx)
	}
	b.WriteString("\n\n请据此输出工作规则纯文本。")
	return b.String()
}

// contextLines 只拼接非空的上下文字段，缺失项不影响生成。
func contextLines(in model.GenerateRulesRequest) string {
	fields := []struct{ name, value string }{
		{"scene_key", in.SceneKey},
		{"scene_label", in.SceneLabel},
		{"task_type", in.TaskType},
		{"task_label", in.TaskLabel},
	}
	var parts []string
	for _, f := range fields {
		if v := strings.TrimSpace(f.value); v != "" {
			parts = append(parts, f.name+": "+v)
		}
	}
	return strings.Join(parts, "\n")
}
