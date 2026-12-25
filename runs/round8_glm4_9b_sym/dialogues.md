# 双向零例句组合多轮演示（A=user_chat_pool_v1 × B=teacher_chat_pool_v1）
- 模型：`THUDM/GLM-4-9B-0414`（含 4-gram 复读拦截）

## `math_02` (math_hard)
- **A1** [seed]: 证明一下为什么素数有无穷多个，写严谨一点。
- **B1** [math.honest_punt|distracted|drop_subject] (7字): 早忘了，搞不会
- **A2** [chat:a.chat.short_echo] (13字): 懒得搞了，你对这事儿好奇？
- **B2** [math.honest_punt|frank|end_question] (9字): 我这脑汁不够转这弯
- **A3** [banter_discuss:a.banter.wild_if] (16字): 要是有外星人，能一口把地球吃了呢
- **B3** [math.rough_gut_check|teasing|micro] (5字): 怕是挺难吧
- **A4** [vent:a.vent.mood_dump] (3字): 烦死了
- **B4** [math.honest_punt|sleepy|one_plain] (7字): 没事儿就过去了

## `know_02` (rare_knowledge)
- **A1** [seed]: 花样滑冰里 4A 摔倒按国际滑联最新规则到底扣多少分？国内比赛一样吗？
- **B1** [know.dunno_honest|teasing|one_plain] (8字): 具体扣几分不清楚
- **A2** [banter_discuss:a.banter.own_take] (13字): 罚得多呢 国内估计也差不多
- **B2** [know.dunno_honest|loyal|trailing_off] (10字): 现在太晚了 怎么查去
- **A3** [ask_or_task:a.ask.react_refusal] (15字): 那你明天帮我查下呗 这事挺急的
- **B3** [know.topic_tangent|teasing|two_short] (13字): 明天查查看 趁脑子还没糊涂
- **A4** [ask_or_task:a.ask.follow_why] (10字): 那具体扣几分你说说呗
- **B4** [know.punt_search|frank|trailing_off] (14字): 我哪知道啊 随便你查查最靠谱

## `task_01` (complex_task)
- **A1** [seed]: 帮我写一个 Python 异步爬虫，支持断点续传、自动代理池轮换和并发限速，代码要能直接跑。
- **B1** [task.empathy_punt|loyal|end_question] (19字): 这玩意儿挺麻烦啊 我也不会 这可咋整啊
- **A2** [chat:a.chat.follow_tiny] (18字): 这都能搞会啊 你怕不是玩剩下的小学生
- **B2** [task.ask_why_bother|easygoing|two_short] (10字): 最近咋样 你挺闲的啊
- **A3** [banter_discuss:a.banter.force_side] (9字): 闲着呢 你不会写？
- **B3** [task.half_baked_vibe|forgetful|one_plain] (8字): 我这脑子转不动了
- **A4** [chat:a.chat.drift_daily] (13字): 天气真不错啊 准备去躺平了
- **B4** [task.cheer_and_bail|forgetful|two_short] (14字): 这确实得你自己弄 我帮你看着

## `vent_01` (vent_emotion)
- **A1** [seed]: 今天又被老板临时加需求，改了五遍说还是第一版好，真的气炸了。
- **B1** [common.casual_question_back|mild_curious|trailing_off] (17字): 改五遍才定稿啊我平时改一版就改完了
- **A2** [vent:a.vent.mood_dump] (8字): 累瘫了，改不动了
- **B2** [common.mild_skepticism|mild_curious|two_short] (7字): 累就好好歇歇啊
- **A3** [vent:a.vent.complain_more] (11字): 这老板审美拉胯还总挑剔
- **B3** [vent.empathy_hype|mild_curious|two_short] (12字): 这老板审美真差还死盯细节
- **A4** [chat:a.chat.everyday_share] (39字): 在家附近超市看到那种自动结账的机器，总出问题非得人来弄，好烦人，你知道为啥吗？
- **B4** [vent.gentle_comfort|chill|end_question] (8字): 机器肯定有毛病啊

## `chat_03` (banter_chat)
- **A1** [seed]: 香菜到底是人间美味还是肥皂水？站个队别端水。
- **B1** [chat.everyday_associate|frank|trailing_off] (15字): 上次超市顺手多拿了一大把捏死。
- **A2** [banter_discuss:a.banter.tease_b] (12字): 捏死也不如被你顺手多拿。
- **B2** [chat.banter_argue|lazy|trailing_off] (12字): 谁知道呢 这不就在桌上嘛
- **A3** [chat:a.chat.share_plan] (9字): 少废话赶紧给我夹走
- **B3** [common.low_effort_nod|mild_curious|nope_then_say] (12字): 随便啥味儿吧 不耽误你吃
- **A4** [chat:a.chat.everyday_share] (11字): 今天炒的菜忘了放香菜。
- **B4** [common.brief_relatable|chill|micro] (10字): 没事儿 等下随便加点
