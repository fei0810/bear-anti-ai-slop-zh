# 好好说话的使用和更新

先挑一条刚写过、自己知道原意的消息。把原句贴给助手，告诉它你想让谁读、读完要做什么。要是只想听听哪里有问题，加一句「先别改」。

> 用 $bear-prose-zh 帮我看看这句话。同事读完，会以为周五就能收到书吗？先别改。
>
> 我争取周五把书寄出去。

这里有两件事。对方只是争取周五寄出，连周五能否寄出都没保证，更没说哪天送到。如果回答里出现了「还没安排快递」，它就多猜了一步。

## 按用途试

| 你手里有什么 | 可以怎么说 |
| --- | --- |
| 同事的一条消息 | 用好好说话帮我回一句。周四下午我能去，上午还得等通知。 |
| 一段已经写好的文字 | 只顺一下第二段。第一段和最后一句是给你看上下文的，别动。 |
| 飞书会前材料 | 给明天开会的同事写份短报。先说要定什么，再给依据，没定的事单独说清。 |
| 博客草稿 | 留下我原来的判断和那点犹豫。哪些事是我亲自做过的，按原文写。 |
| 一段讲稿 | 把这段改成我在会上能直接说的话。听众看不到图，比较时说清两组各有多少人。 |

可以用[旧书交换的同一份材料](../skills/bear-prose-zh/references/one-story.md)试三种文体，或读[原句、改后和理由](../skills/bear-prose-zh/references/examples.md)。这些都是为说明写法编的例子。

## 安装

不装 Skill 也可以先用[通用基础版](../prompts/通用基础版.txt)，或去[项目页](https://kaopubear.top/bear-anti-ai-slop-zh/)复制长短版。想让助手按文体查规范、核对成稿，再选下面的一种方式安装。

**平时只用发布版。** [下载 ZIP](https://github.com/fei0810/bear-anti-ai-slop-zh/releases/latest/download/bear-prose-zh.zip)，解压后将整个 `bear-prose-zh` 目录放入客户端的技能目录。Codex 可放在 `~/.codex/skills/`，Claude Code 可放在 `~/.claude/skills/`，支持共享目录的客户端可放在 `~/.agents/skills/`。已有同名目录时先移到技能目录之外备份。检查路径结尾是 `bear-prose-zh/SKILL.md`，旁边有 `references` 和 `scripts`。

**经常边用边改。** 在支持符号链接的 macOS 或 Linux 上，用下面的命令让选中的客户端共用一份源码。已经有仓库时直接进入仓库，跳过克隆。只用一个客户端就只保留对应的目录名。脚本不会覆盖已有的其他安装。

```sh
git clone https://github.com/fei0810/bear-anti-ai-slop-zh.git
cd bear-anti-ai-slop-zh
python3 -B scripts/link_skill.py agents codex claude
python3 -B scripts/link_skill.py --verify agents codex claude
```

安装或更新后开一个新对话，明确点名 `$bear-prose-zh`。若客户端没有列出它，重新加载技能或重启客户端，再核对安装路径。旧对话可能保留之前的规则。已有其他写作技能时，直接说「这次只用好好说话」即可。

## 随用随改

遇到不满意的句子，保留提问、原文和回答里出问题的那一句，告诉助手你在意的差别。比如可以直接发这段反馈。

> 好好说话这次把「争取周五寄出」写成了「周五送到」。请修正这次的稿子，也把这个问题补进 Skill。用「保证周五送到」再试一次，别把原本确定的事改含糊。先在本机试。

只想改这篇稿子，就说「这次这样写」。需要长期沿用时再说明适用范围。某篇文章的语气留在那篇里，报告的要求放在[报告说明](../skills/bear-prose-zh/references/report.md)，跨场景都成立的原则才写进[主文件](../skills/bear-prose-zh/SKILL.md)。真实原稿和对话留在本地。写入公开案例和测试时换成虚构材料，保留会引起误解的条件。

改完用原问题和一个相反的例子各试一次。先看助手有没有读到这份 Skill，再比较事实、承诺和语气。脚本可以检查一部分格式、用词、链接和披露风险。它判断不了你有没有说过某句话，也不能替你确认读起来像不像自己。

## 更新和回退

**下载版**从[版本页](https://github.com/fei0810/bear-anti-ai-slop-zh/releases)取新包，先把旧目录移出技能目录，再换上完整的新目录。需要退回时换回备份或指定版本的包。不要把新旧文件叠在一起。

**链接版**直接读取本地仓库里的文件。改完就能在新对话里试，不需要反复安装。本机未提交的修改也会生效。需要拉取远端更新时先看 `git status --short`。有输出就先核对并保存本地修改，工作区干净且在主分支时再运行 `git pull --ff-only`。没有后台自动拉取、上传或发布。

在仓库根目录用 Python 3.9 或更高版本运行以下命令，只用标准库。

```sh
python3 -B scripts/check.py
python3 -B scripts/link_skill.py --verify agents codex claude
```

第一条核对入口、基础版、文档链接，并运行中文编辑、报告和整合检查的测试。第二条按安装时选的目录检查链接。保留每次验证过的改动为独立提交，方便用 `git revert` 撤销对应提交，再运行一次检查。想先停用链接版，可运行 `python3 -B scripts/link_skill.py --unlink agents codex claude`，仅移除指向当前仓库的链接，源码保留。

维护者发布前先在干净的已提交版本上运行 `python3 -B scripts/check.py --zip dist/bear-prose-zh.zip`。用新文件名或先归档上次产物。脚本只打包提交里的 Skill 与许可，读回后输出提交号和校验值。发布时把安装包作为同名附件放到相应版本，再校验项目页实际下载到的文件。
