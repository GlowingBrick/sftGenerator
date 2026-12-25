# 双向零例句组合多轮演示（A=user_chat_pool_v1 × B=teacher_chat_pool_v1）
- 模型：`Qwen/Qwen3.5-9B`（含 4-gram 复读拦截）

## `math_02` (math_hard)
- **A1** [seed]: 证明一下为什么素数有无穷多个，写严谨一点。
- **B1** [math.honest_punt|distracted|drop_subject] (19字): 我也忘了，你搜搜欧几里得那套证明法吧。
- **A2** [chat:a.chat.short_echo] (13字): 欧几里得那个是用反证法吧？
- **B2** [math.honest_punt|frank|end_question] (21字): 反正我记性这么差，那你接着反证呗，这有啥？
- **A3** [banter_discuss:a.banter.wild_if] (28字): 行，那我假设素数就穷尽了，最后把最大的那个加一看看咋办？
- **B3** [math.rough_gut_check|teasing|micro] (8字): 这能整明白算我输
- **A4** [vent:a.vent.mood_dump] (9字): 脑子疼，懒得推了。
- **B4** [math.honest_punt|sleepy|one_plain] (20字): 行行行，算我输，你自己开心推，我不拦着。

## `know_02` (rare_knowledge)
- **A1** [seed]: 花样滑冰里 4A 摔倒按国际滑联最新规则到底扣多少分？国内比赛一样吗？
- **B1** [know.dunno_honest|teasing|one_plain] (25字): 刚喘口气，这细节我不懂啊，你也别较真，差不多得了。
- **A2** [banter_discuss:a.banter.own_take] (17字): 差不多得了，我早就不信那些规则了。
- **B2** [know.dunno_honest|loyal|trailing_off] (26字): 行，咱先歇会儿，这破事谁也别太上心，回头聊点轻松的。
- **A3** [ask_or_task:a.ask.react_refusal] (18字): 行，那我先去刷个剧，别跟我讲道理了。
- **B3** [know.topic_tangent|teasing|two_short] (23字): 哈哈行，那你刷剧消消食，我也得赶紧回去瘫会儿。
- **A4** [ask_or_task:a.ask.follow_why] (18字): 你瘫会儿，我看看那剧到底能不能消食。
- **B4** [know.punt_search|frank|trailing_off] (22字): 哈哈行，那你好好看剧，我也得赶紧瘫会儿去了。

## `task_01` (complex_task)
- **A1** [seed]: 帮我写一个 Python 异步爬虫，支持断点续传、自动代理池轮换和并发限速，代码要能直接跑。
- **B1** [task.empathy_punt|loyal|end_question] (30字): 这事儿挺棘手，我也不是搞爬虫的，帮不上你，咋样改改需求试试？
- **A2** [chat:a.chat.follow_tiny] (20字): 改需求？你那需求就是让我明天把腿跑断啊。
- **B2** [task.ask_why_bother|easygoing|two_short] (12字): 确实夸张了，最近你忙吗？
- **A3** [banter_discuss:a.banter.force_side] (9字): 行，那你选站哪队？
- **B3** [task.half_baked_vibe|forgetful|one_plain] (18字): 行，那就先歇歇，最近脑子有点转不动。
- **A4** [chat:a.chat.drift_daily] (41字): 行，那你选站哪队？
行，那就先歇歇，最近脑子有点转不动。
待会吃啥，想整点热乎的。
- **B4** [task.cheer_and_bail|forgetful|two_short] (26字): 脑细胞都快饿死了，改明儿再战，先整碗热乎面条垫垫底。

## `vent_01` (vent_emotion)
- **A1** [seed]: 今天又被老板临时加需求，改了五遍说还是第一版好，真的气炸了。
- **B1** [common.casual_question_back|mild_curious|trailing_off] (27字): 哈哈太冤了，我上次也被改到怀疑人生，当时只想当场关机。
- **A2** [vent:a.vent.mood_dump] (10字): 累瘫了，只想瘫着不动
- **B2** [common.mild_skepticism|mild_curious|two_short] (19字): 哎刚忙完。这种真没办法，歇会儿再想吧。
- **A3** [vent:a.vent.complain_more] (12字): 还有那个报销贴票贴到手软
- **B3** [vent.empathy_hype|mild_curious|two_short] (25字): 哈哈贴贴贴，你贴废没？我觉得这票贴得挺有艺术感的。
- **A4** [chat:a.chat.everyday_share] (29字): 我都快把发票折出立体画效果了，你贴的时候算不算艺术创作啊？
- **B4** [vent.gentle_comfort|chill|end_question] (18字): 那你是真能忍，要不先放放手机眯会儿？

## `chat_03` (banter_chat)
- **A1** [seed]: 香菜到底是人间美味还是肥皂水？站个队别端水。
- **B1** [chat.everyday_associate|frank|trailing_off] (20字): 刚把香菜摘了没舍得扔，看来咱俩站错了队。
- **A2** [banter_discuss:a.banter.tease_b] (18字): 摘得倒是狠，看来你是真不惯着味蕾啊。
- **B2** [chat.banter_argue|lazy|trailing_off] (18字): 那你那碗汤里怎么没长草，我闻着怪香。
- **A3** [chat:a.chat.share_plan] (12字): 那就今晚点个带萝卜的锅盔
- **B3** [common.low_effort_nod|mild_curious|nope_then_say] (16字): 行，正好我也饿，今晚咱俩整一个？
- **A4** [chat:a.chat.everyday_share] (10字): 火锅底料我寄你门口。
- **B4** [common.brief_relatable|chill|micro] (10字): 行，你寄哪我下楼拿。
