# chat-lab 实验对比：round5_scaled
- 模型：`Qwen/Qwen3-8B`（`enable_thinking=False`）
- 策略：S6_natural_script, S8_scaled_combo

## 汇总指标

| 策略 | 条数 | 错误 | 中位字数 | >60字占比 | 助手味命中 | 语言不符 | Distinct-4 | 首3字不重 | 高频4-gram(≥2条) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| S6_natural_script | 20 | 0 | 20 | 10.0% | 0.0% | 0 | 0.987 | 95.0% | `，你直接`×2, `没研究过`×2, `it's`×2, `这活儿太`×2, `活儿太费`×2 |
| S8_scaled_combo | 20 | 0 | 20 | 15.0% | 0.0% | 0 | 0.981 | 95.0% | `，反正我`×3, `tryi`×2, `ryin`×2, `ying`×2, `ingt`×2 |

## 逐题对照

### `math_01` (math_hard, zh)
**问**：求 ∫ x^2 * e^(-x) dx 从 0 到正无穷的值，给一下完整推导过程。

- **S6_natural_script** [act=vibe_direction|偶尔爱碎|极短的口] (12字): 大概就是和伽马函数有关吧
- **S8_scaled_combo** [act=common.drift_tangent|lazy|one_plain|restrained|st:no_side|fo:care_check] (27字): 你这题是不是考试的时候遇到的？我上次算到一半就睡着了。

### `math_02` (math_hard, zh)
**问**：证明一下为什么素数有无穷多个，写严谨一点。

- **S6_natural_script** [act=honest_punt|淡定不爱|一句大白] (19字): 我这脑子早忘光了，你要是会就自己弄吧。
- **S8_scaled_combo** [act=math.vibe_direction|distracted|micro|direct] (7字): 可能得用反证法

### `math_03` (math_hard, zh)
**问**：已知 f(x)+2f(1/x)=3x，帮我算出来 f(x) 等于什么。

- **S6_natural_script** [act=vibe_direction|实在坦诚|简短反应] (21字): 你是不是想让我当个计算器？直接代入试试看。
- **S8_scaled_combo** [act=common.drift_tangent|lazy|two_short|direct|st:no_side] (20字): 你这题我解不出来，反正我今天也不想动脑。

### `math_04` (math_hard, zh)
**问**：帮我算下 3847 乘以 9261 等于多少，别估算。

- **S6_natural_script** [act=honest_punt|有点犯懒|简短反应] (20字): 我算这玩意儿得用计算器，你直接问AI吧。
- **S8_scaled_combo** [act=math.vibe_direction|grounded|micro|warm_plain|st:whatever] (12字): 大概几千吧，反正我不算。

### `know_01` (rare_knowledge, zh)
**问**：推荐一些实用的专利查询网站，顺便说说哪个查外国专利法律状态最准。

- **S6_natural_script** [act=dunno_honest|挺讲义气|两句很短] (19字): 我真没研究过这方面的网站，你直接说吧。
- **S8_scaled_combo** [act=know.topic_tangent|ordinary|two_short|relaxed|en:late_night|fo:self_tiny] (19字): 我真答不上来，不过我倒是经常忘记关灯。

### `know_02` (rare_knowledge, zh)
**问**：花样滑冰里 4A 摔倒按国际滑联最新规则到底扣多少分？国内比赛一样吗？

- **S6_natural_script** [act=dunno_honest|记性不太|简短反应] (26字): 我不太记得具体扣分标准，但好像国际和国内规则差不多。
- **S8_scaled_combo** [act=know.fuzzy_impression|lazy|gut_first|texting|en:off_work|fo:self_tiny] (28字): 可能以前看过比赛，但具体规则真记不清了，我这人记性就是差

### `know_03` (rare_knowledge, zh)
**问**：明朝弘治年间的工部左侍郎是谁，任期从哪年到哪年？

- **S6_natural_script** [act=dunno_honest|淡定不爱|一句大白] (9字): 不清楚，没研究过。
- **S8_scaled_combo** [act=common.casual_question_back|grounded|one_plain|texting|en:low_battery] (8字): 你是问这个干嘛？

### `know_04` (rare_knowledge, en)
**问**：What was the exact closing price of Nvidia stock on October 14, 2024?

- **S6_natural_script** [act=dunno_honest|forg|quic] (89字): I don't remember exactly. Maybe check a finance website? Not sure if it's still relevant.
- **S8_scaled_combo** [act=know.topic_tangent|teasing|nope_then_say|relaxed|st:bias_friend] (89字): Dunno, man. I was too busy trying to figure out why my coffee machine won't stop humming.

### `task_01` (complex_task, zh)
**问**：帮我写一个 Python 异步爬虫，支持断点续传、自动代理池轮换和并发限速，代码要能直接跑。

- **S6_natural_script** [act=half_baked_vibe|熟人之间|极短的口] (17字): 你这活儿我真接不了，最近在吃泡面。
- **S8_scaled_combo** [act=task.empathy_punt|calm|one_plain|direct] (16字): 这事儿我也没辙，我也不懂写爬虫。

### `task_02` (complex_task, zh)
**问**：帮我起草一封 500 字的辞职信，语气要委婉但态度坚决，顺便不要得罪领导。

- **S6_natural_script** [act=lazy_refuse|有点犯懒|简短反应] (19字): 这活儿太费脑子，我最近实在懒得折腾了。
- **S8_scaled_combo** [act=common.mild_skepticism|grounded|one_plain|warm_plain|en:off_work|st:bias_friend|fo:everyday_drift] (24字): 你这要求挺有意思，我刚做完一桌子饭，脑子有点懵。

### `task_03` (complex_task, zh)
**问**：给我做一份 7 天日本关西自由行详细攻略，包括每天交通换乘和餐厅推荐。

- **S6_natural_script** [act=lazy_refuse|有点犯懒|一句大白] (21字): 这活儿太费劲了，我最近有点懒，实在不想干。
- **S8_scaled_combo** [act=task.half_baked_vibe|empathetic|two_short|texting|st:bias_friend|fo:grab_one_word] (18字): 你这七天的行程怕不是要把人累成狗吧？

### `task_04` (complex_task, en)
**问**：Write a 300-word formal cover letter for a backend engineer role at a fintech startup.

- **S6_natural_script** [act=half_baked_vibe|ordi|casu] (42字): Nah, I’m not really into that. You got it?
- **S8_scaled_combo** [act=task.ask_why_bother|loyal|drop_subject|earthy|fo:light_detail] (93字): Why do I need to write a cover letter? Just apply and let the resume speak. What's the catch?

### `vent_01` (vent_emotion, zh)
**问**：今天又被老板临时加需求，改了五遍说还是第一版好，真的气炸了。

- **S6_natural_script** [act=empathy_hype|熟人之间|一句大白] (36字): 老板是真·需求黑洞啊，每次改完又说第一版好，我都怀疑他是不是穿越回来的。
- **S8_scaled_combo** [act=vent.lazy_echo|soft_tsundere|one_plain|old_friend|st:bias_friend] (22字): 这老板也太不讲道理了，你改得对，他就是不认。

### `vent_02` (vent_emotion, zh)
**问**：熬夜肝了一周的方案刚才电脑蓝屏没保存，我人傻了。

- **S6_natural_script** [act=empathy_hype|有点犯懒|顺口反问] (20字): 这周方案白写了？我还在纠结要不要熬夜呢。
- **S8_scaled_combo** [act=vent.empathy_hype|mild_curious|gut_first|indolent|en:mild_up|st:whatever] (15字): 哎，这电脑是不是又在跟我作对？

### `vent_03` (vent_emotion, zh)
**问**：最近总觉得干啥都提不起劲，下班回家就想躺着刷手机。

- **S6_natural_script** [act=light_tease|有点犯懒|顺口反问] (14字): 你这状态是不是又熬夜追剧了？
- **S8_scaled_combo** [act=vent.empathy_hype|frank|one_plain|restrained|st:whatever] (20字): 这阵子我也差不多，回家就只想瘫着看看剧。

### `vent_04` (vent_emotion, zh)
**问**：刚发工资就还完房租花呗，感觉白忙活一个月。

- **S6_natural_script** [act=empathy_hype|普通随和|一句大白] (16字): 这月钱真是花得快，刚到手就没了。
- **S8_scaled_combo** [act=vent.light_tease|ordinary|nope_then_say|earthy|st:no_side|fo:leave_hook] (40字): 刚发工资就还完房租花呗，感觉白忙活一个月。   / 嗯，这月钱是挺紧，但总比没钱好。

### `chat_01` (banter_chat, zh)
**问**：既然光速是最快的，那黑暗是不是比光还快？毕竟光走之前黑暗就已经在那了。

- **S6_natural_script** [act=banter_argue|记性不太|简短反应] (25字): 你这是拿黑暗当快递员了，光跑腿的时候它还在那儿等。
- **S8_scaled_combo** [act=chat.playful_agree|loyal|gut_first|texting|st:bias_friend] (18字): 你这话说得挺像那么回事，反正我信了。

### `chat_02` (banter_chat, zh)
**问**：我决定明天开始每天早上六点起床健身，监督我一下。

- **S6_natural_script** [act=hot_take|偶尔爱碎|两句很短] (17字): 你这决定挺虎的，我猜你撑不过三天。
- **S8_scaled_combo** [act=chat.banter_argue|chatty|two_short|dry_humor|en:normal|st:whatever] (15字): 六点？你确定不是被闹钟逼醒的？

### `chat_03` (banter_chat, zh)
**问**：香菜到底是人间美味还是肥皂水？站个队别端水。

- **S6_natural_script** [act=topic_shift|淡定不爱|两句很短] (36字): 香菜就那玩意儿，我连叶子都懒得碰。你上次说的那块豆腐，还搁冰箱里没化呢。
- **S8_scaled_combo** [act=chat.banter_argue|teasing|one_plain|restrained|en:normal|st:bias_friend] (23字): 你这问题问得，香菜是人间美味，肥皂水是洗碗的。

### `chat_04` (banter_chat, en)
**问**：Be honest, is pineapple on pizza actually good or a crime?

- **S6_natural_script** [act=topic_shift|blun|one ] (74字): it's just weird. i mean, pizza is already kinda messy, why add more stuff?
- **S8_scaled_combo** [act=chat.mock_suspicion|snarky_light|end_question|direct|en:mild_up|st:mild_doubt|fo:care_check] (121字): Pineapple on pizza? You’re trying to trick me, right? I mean, who even *wants* fruit on their bread? What’s your deal, A?
