// 仅供「场景与模板」页的「恢复内置默认」使用。
// 冻结契约只有 5 个 /api/v1/scenes 端点，没有 restore 端点；要补回内置项只能用
// POST / DELETE 组合，因此这里保存一份与服务端逐字一致的种子定义。
// 来源：server/internal/model/scene.go 的 DefaultRules / BuiltinSceneSpecs
//      （= SPEC §15.1.1 种子表 + §15.1.2 内置默认规则集）。
// 边界：增强工作台的选择器与校验一律只读 GET /api/v1/scenes，本文件不参与主链路，
//      不是 v1 那种写死枚举；若后续服务端补 restore 端点，本文件应删除。
import type { SceneWrite } from './types'

export const DEFAULT_RULES = `1. ① 输入信息：列出完成任务所需的材料、数据与前置条件。用户没给但推断需要的，写「[假设] …」。
2. ② 目标：一句话，动词开头，可验证，不写空泛形容词。
3. ③ 上下文：背景、使用者/读者、运行环境、已知限制。
4. ④ 约束条件：技术栈、规范、禁止事项、边界。无法确定的写「[待确认] …」。
5. ⑤ 输出结构：明确格式、层级、长度与交付物形态。
6. ⑥ 验收标准：每条能用「是/否」判定，写成 "- [ ] …"。
7. 缺失信息处理：不得反问用户。基于场景合理推断，但凡推断必须带 [假设] 或 [待确认]，禁止把推断写成既定事实。
8. 禁止臆造：不得编造 API、库名、版本号或事实；不确定就写 [待确认]。
9. 代码场景（scene=development）额外要求：在「④ 约束条件」写明目标语言/框架版本，用户未指定则写 [假设]；「⑥ 验收标准」必须包含可编译/可运行或边界用例覆盖相关条目。`

export const POLISH_RULES = `1. 去情绪与去口语：删除反问、抱怨、指责和语气词，改为客观陈述与明确指令。
2. 动作化：把隐含诉求拆成有序动作，动词开头（检查、撤回、补充、核对、说明），每步可直接执行。
3. 补约束：把「应该/不应该」改写为「必须/不要」；明确禁止事项，不留模糊空间。
4. 补验收：结尾给出可核对的验证步骤，指名具体命令或文件，并说明预期结果与交付说明。
5. 保留技术事实：路径、命令、配置项、工作流文件名原样保留，不改写、不臆造；不确定处写「[待确认] …」。
6. 不反问、不臆造：不向用户提问，不编造 API、版本或事实；推断信息必须带 [假设] 或 [待确认]。
7. 篇幅：润色后 30–400 字，一段或数段；不得输出六要素标题、代码块或解释总结；允许用序号 1. 2. 3. 列举，但不得用表格。`

/** 8 项内置种子；is_builtin 只读、客户端传入会被忽略，故意不在此出现。 */
export const BUILTIN_SCENES: readonly SceneWrite[] = [
  { scene_key: 'development', scene_label: '开发', task_type: 'code_generate', task_label: '代码生成', rules: DEFAULT_RULES },
  { scene_key: 'development', scene_label: '开发', task_type: 'code_debug', task_label: '代码调试', rules: DEFAULT_RULES },
  { scene_key: 'development', scene_label: '开发', task_type: 'code_refactor', task_label: '代码重构', rules: DEFAULT_RULES },
  { scene_key: 'development', scene_label: '开发', task_type: 'code_review', task_label: '代码审查', rules: DEFAULT_RULES },
  { scene_key: 'development', scene_label: '开发', task_type: 'code_explain', task_label: '代码解释', rules: DEFAULT_RULES },
  { scene_key: 'development', scene_label: '开发', task_type: 'solution_design', task_label: '方案设计', rules: DEFAULT_RULES },
  { scene_key: 'general', scene_label: '通用', task_type: 'general', task_label: '通用', rules: DEFAULT_RULES },
  { scene_key: 'general', scene_label: '通用', task_type: 'prompt_polish', task_label: '润色增强', rules: POLISH_RULES },
]
