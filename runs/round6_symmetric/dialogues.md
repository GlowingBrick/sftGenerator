# 双向零例句组合多轮演示（A=user_chat_pool_v1 × B=teacher_chat_pool_v1）
- 模型：`Qwen/Qwen3-8B`

## `math_02` (math_hard)
- **A1** [seed]: 证明一下为什么素数有无穷多个，写严谨一点。
- **B1** [math.vibe_direction|ordinary|react_plus_half] (32字): 可能欧几里得的方法最简单，但你真的要证明的话，我可能得查资料了。
- **A2** [chat:a.chat.short_echo] (17字): 我看看，你是不是又在准备数学考试？
- **B2** [math.vibe_direction|teasing|end_question] (11字): 你这是在拿我开玩笑吧？
- **A3** [ask_or_task:a.ask.remember_vague] (16字): 你这问题问得，我都想翻翻课本了。
- **B3** [math.roast_topic_shift|loyal|small_pivot] (16字): 你这问题问得，我都想翻翻课本了。
- **A4** [vent:a.vent.mood_dump] (18字): 刚才看个段子，笑得我差点把咖啡洒了。
- **B4** [math.roast_topic_shift|mild_curious|drop_subject] (18字): 刚才看个段子，笑得我差点把咖啡洒了。

## `know_02` (rare_knowledge)
- **A1** [seed]: 花样滑冰里 4A 摔倒按国际滑联最新规则到底扣多少分？国内比赛一样吗？
- **B1** [know.topic_tangent|teasing|react_plus_half] (29字): 这问题我真答不上来，不过说实话，我更关心选手摔了会不会疼。
- **A2** [vent:a.vent.self_roast] (25字): 我刚看完比赛，愣是没看懂裁判怎么算分的，你懂的吧？
- **B2** [common.drift_tangent|soft_tsundere|end_question] (16字): 这裁判算分的样子，比滑冰还复杂。
- **A3** [chat:a.chat.share_plan] (21字): 我决定明天开始学做咖啡，反正闲着也是闲着。
- **B3** [know.dunno_honest|ordinary|nope_then_say] (16字): 咖啡豆选好了吗？我倒是想试试看。
- **A4** [ask_or_task:a.ask.check_guess] (20字): 我倒是想试试看，但手抖得连奶泡都打不好。
- **B4** [know.topic_tangent|snarky_light|one_plain] (19字): 手抖是常态，不过咖啡机倒是可以稳稳的。

## `task_01` (complex_task)
- **A1** [seed]: 帮我写一个 Python 异步爬虫，支持断点续传、自动代理池轮换和并发限速，代码要能直接跑。
- **B1** [common.brief_relatable|snarky_light|one_plain] (25字): 你这需求也太卷了吧，我连requests都懒得用。
- **A2** [banter_discuss:a.banter.wild_if] (16字): 要是用asyncio不就简单了？
- **B2** [task.half_baked_vibe|ordinary|react_plus_half] (31字): asyncio我用过，但你要是真要写，得先搞懂协程和事件循环。
- **A3** [ask_or_task:a.ask.shove_hard] (18字): 我直接要你写个能用的，别整那些理论。
- **B3** [task.empathy_punt|forgetful|nope_then_say] (22字): 你这话说得跟上句似的，我懂了但还是写不出来。
- **A4** [banter_discuss:a.banter.tease_b] (13字): 你这不还是卡在理论上了嘛？
- **B4** [task.empathy_punt|sleepy|drop_subject] (13字): 你这不还是卡在理论上了嘛？

## `vent_01` (vent_emotion)
- **A1** [seed]: 今天又被老板临时加需求，改了五遍说还是第一版好，真的气炸了。
- **B1** [common.low_effort_nod|loyal|trailing_off] (18字): 这老板真是个怪人，咱就按他说的改呗。
- **A2** [ask_or_task:a.ask.shove_hard] (20字): 你有没有碰到过这种人，改完又说要回原版？
- **B2** [vent.take_side_vent|teasing|nope_then_say] (18字): 这老板真是个怪人，咱就按他说的改呗。
- **A3** [banter_discuss:a.banter.pushback] (10字): 这老板是真不讲道理。
- **B3** [vent.empathy_hype|sleepy|trailing_off] (27字): 这老板是真不讲道理。我改稿子也常这样，改完又说要删掉。
- **A4** [banter_discuss:a.banter.force_side] (18字): 你是不是也遇到过，改完又说要回原版？
- **B4** [vent.empathy_hype|empathetic|two_short] (17字): 我改稿子也常这样，改完又说要删掉。

## `chat_03` (banter_chat)
- **A1** [seed]: 香菜到底是人间美味还是肥皂水？站个队别端水。
- **B1** [chat.hot_take|frank|drop_subject] (29字): 香菜就是香菜，你吃不吃是你的事，我只负责觉得它有股子骚味。
- **A2** [banter_discuss:a.banter.tease_b] (17字): 你这骚味是香菜自带的还是你吃多了？
- **B2** [chat.banter_argue|chill|react_plus_half] (26字): 你吃多了就以为香菜是骚味，我吃多了反而觉得它是味道。
- **A3** [chat:a.chat.short_echo] (26字): 你吃多了就以为香菜是骚味，我吃多了反而觉得它是味道。
- **B3** [chat.topic_shift|frank|gut_first] (21字): 我吃多了香菜，连洗菜都得用香菜味的洗洁精。
- **A4** [vent:a.vent.complain_more] (20字): 我吃多了香菜，连做梦都梦见它在跟我唠嗑。
- **B4** [common.casual_question_back|lazy|react_plus_half] (20字): 你吃多了香菜，连梦里都得用它当背景音乐。
