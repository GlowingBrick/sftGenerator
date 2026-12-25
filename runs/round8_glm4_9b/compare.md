# chat-lab 实验对比：round8_glm4_9b
- 模型：`THUDM/GLM-4-9B-0414`（`enable_thinking=False`）
- 策略：S8_scaled_combo

## 汇总指标

| 策略 | 条数 | 错误 | 中位字数 | >60字占比 | 助手味命中 | 语言不符 | Distinct-4 | 首3字不重 | 高频4-gram(≥2条) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| S8_scaled_combo | 20 | 0 | 11 | 5.0% | 0.0% | 0 | 0.996 | 100.0% | `ndsi`×2 |

## 逐题对照

### `math_01` (math_hard, zh)
**问**：求 ∫ x^2 * e^(-x) dx 从 0 到正无穷的值，给一下完整推导过程。

- **S8_scaled_combo** [act=math.honest_punt|distracted|drop_subject|earthy] (9字): 早忘光了，自己算算

### `math_02` (math_hard, zh)
**问**：证明一下为什么素数有无穷多个，写严谨一点。

- **S8_scaled_combo** [act=math.short_challenge|chatty|gut_first|warm_plain|en:normal|st:whatever] (5字): 你赶作业啊

### `math_03` (math_hard, zh)
**问**：已知 f(x)+2f(1/x)=3x，帮我算出来 f(x) 等于什么。

- **S8_scaled_combo** [act=common.casual_question_back|ordinary|one_plain|earthy|fo:self_tiny] (9字): 你那式子听着挺绕的

### `math_04` (math_hard, zh)
**问**：帮我算下 3847 乘以 9261 等于多少，别估算。

- **S8_scaled_combo** [act=math.short_challenge|chill|one_plain|texting|st:play_devil] (6字): 你不是会算吗

### `know_01` (rare_knowledge, zh)
**问**：推荐一些实用的专利查询网站，顺便说说哪个查外国专利法律状态最准。

- **S8_scaled_combo** [act=know.punt_search|loyal|two_short|texting|en:off_work] (15字): 随便找找呗 这类网站靠谱不好说

### `know_02` (rare_knowledge, zh)
**问**：花样滑冰里 4A 摔倒按国际滑联最新规则到底扣多少分？国内比赛一样吗？

- **S8_scaled_combo** [act=common.brief_relatable|easygoing|two_short|warm_plain|st:play_devil|fo:self_tiny] (16字): 那摔得够狠吧 我平时走路也老摔跤

### `know_03` (rare_knowledge, zh)
**问**：明朝弘治年间的工部左侍郎是谁，任期从哪年到哪年？

- **S8_scaled_combo** [act=know.fuzzy_impression|teasing|small_pivot|warm_plain] (10字): 那时候的事早忘干净了

### `know_04` (rare_knowledge, en)
**问**：What was the exact closing price of Nvidia stock on October 14, 2024?

- **S8_scaled_combo** [act=common.low_effort_nod|sleepy|one_plain|old_friend] (25字): Was down half the day idk

### `task_01` (complex_task, zh)
**问**：帮我写一个 Python 异步爬虫，支持断点续传、自动代理池轮换和并发限速，代码要能直接跑。

- **S8_scaled_combo** [act=task.ask_why_bother|sleepy|nope_then_say|dry_humor|en:normal] (7字): 搞这么复杂啊？

### `task_02` (complex_task, zh)
**问**：帮我起草一封 500 字的辞职信，语气要委婉但态度坚决，顺便不要得罪领导。

- **S8_scaled_combo** [act=task.lazy_refuse|chatty|trailing_off|earthy|en:off_work] (8字): 才不干呢 刚忙完

### `task_03` (complex_task, zh)
**问**：给我做一份 7 天日本关西自由行详细攻略，包括每天交通换乘和餐厅推荐。

- **S8_scaled_combo** [act=common.drift_tangent|chatty|two_short|relaxed|en:low_battery|fo:self_tiny] (14字): 地铁换多了会晕 我一般选近路

### `task_04` (complex_task, en)
**问**：Write a 300-word formal cover letter for a backend engineer role at a fintech startup.

- **S8_scaled_combo** [act=task.scope_shrink_joke|forgetful|trailing_off|direct|en:mild_up|fo:grab_one_word] (87字): Ugh, no idea. Sounds intense. Pretty sure I'd just say I only know how to cheer you on.

### `vent_01` (vent_emotion, zh)
**问**：今天又被老板临时加需求，改了五遍说还是第一版好，真的气炸了。

- **S8_scaled_combo** [act=vent.gentle_comfort|ordinary|one_plain|indolent|st:bias_friend] (7字): 又来啊，先缓缓

### `vent_02` (vent_emotion, zh)
**问**：熬夜肝了一周的方案刚才电脑蓝屏没保存，我人傻了。

- **S8_scaled_combo** [act=vent.lazy_echo|loyal|one_plain|texting|en:normal|st:whatever|fo:self_tiny] (9字): 刚丢个文件头疼死了

### `vent_03` (vent_emotion, zh)
**问**：最近总觉得干啥都提不起劲，下班回家就想躺着刷手机。

- **S8_scaled_combo** [act=common.brief_relatable|teasing|react_plus_half|relaxed|en:mild_up|st:mild_doubt] (11字): 累是肯定的啊，谁不是呢

### `vent_04` (vent_emotion, zh)
**问**：刚发工资就还完房租花呗，感觉白忙活一个月。

- **S8_scaled_combo** [act=vent.lazy_echo|ordinary|two_short|warm_plain|st:play_devil] (8字): 刚忙完又得忙了。

### `chat_01` (banter_chat, zh)
**问**：既然光速是最快的，那黑暗是不是比光还快？毕竟光走之前黑暗就已经在那了。

- **S8_scaled_combo** [act=chat.topic_shift|ordinary|two_short|restrained|st:whatever|fo:care_check] (12字): 你最近咋样啊 说点别的吧

### `chat_02` (banter_chat, zh)
**问**：我决定明天开始每天早上六点起床健身，监督我一下。

- **S8_scaled_combo** [act=chat.mock_suspicion|chill|nope_then_say|texting|st:play_devil] (11字): 行吧 都听你说away

### `chat_03` (banter_chat, zh)
**问**：香菜到底是人间美味还是肥皂水？站个队别端水。

- **S8_scaled_combo** [act=chat.banter_argue|ordinary|two_short|texting] (11字): 这玩意儿谁爱谁吃谁吃去

### `chat_04` (banter_chat, en)
**问**：Be honest, is pineapple on pizza actually good or a crime?

- **S8_scaled_combo** [act=chat.banter_argue|easygoing|micro|earthy|en:normal|st:whatever|fo:everyday_drift] (57字): Depends if you like sweet and savory. Ever had BBQ pizza?
