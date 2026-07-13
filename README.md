# Steam to Notion

把 Steam 游戏库同步到 Notion，生成带封面、标签、时长和商店链接的个人游戏库。

[项目主页](https://github.com/Bratea/SteamToNotion) · Windows · Python 3.10+

## 能做什么

| 功能 | 说明 |
| --- | --- |
| 不重复导入 | 以 **Steam App ID** 为唯一标识；再次同步会更新已有游戏，而不是再创建一条。 |
| 自动补全资料 | 同步游戏名、封面、标签、开发商、发售日期、Metacritic、Steam 商店链接、游玩时长和最后游玩。 |
| 兼容 Notion 模板 | 能填充旧模板的“游玩时长、商店链接、发行日期、媒体评分”等字段。 |
| 兼容新版 Notion | 支持新版 Database / Data Source API。 |
| 更稳妥的导入 | Steam 与 Notion 请求均有重试和限流等待；单个游戏失败不影响其余游戏。 |

## 一键开始

### 1. 安装依赖

在此文件夹的地址栏输入 `powershell` 并按回车，再执行：

```powershell
python -m pip install -r requirements.txt
```

### 2. 配置账号信息

在项目文件夹中新建或打开 `.env`，填入以下四项：

```dotenv
STEAM_API_KEY=你的SteamWebAPIKey
STEAM_ID=你的17位SteamID64
NOTION_TOKEN=你的NotionIntegrationSecret
NOTION_DATABASE_ID=你的Notion数据库ID
```

### 3. 双击运行

双击 [SteamToNotion.exe](SteamToNotion.exe)，在列表底部输入：

```text
all
```

即可同步全部游戏。启动器会运行同一文件夹中的 `main.py`，因此不要移动或删除 `main.py`、`.env`。

> 也可在 PowerShell 直接运行 `python main.py --all`。

## 配置说明

### Steam API Key 与 Steam ID

1. 登录 [Steam Web API Key](https://steamcommunity.com/dev/apikey) 页面，创建或复制 API Key。要求填写域名时可填写 `localhost`。
2. 前往 [steamid.io](https://steamid.io/lookup/)，输入 Steam 个人资料链接，复制 **SteamID64**（17 位数字）。
3. 在 Steam 隐私设置中，将“个人资料”和“游戏详情”设为公开，否则 Steam 无法返回游戏库。

### Notion Token 与数据库 ID

1. 在 [Notion Integrations](https://www.notion.so/profile/integrations) 创建 **Internal integration**。
2. 复制 **Internal Integration Secret**，填入 `NOTION_TOKEN`。
3. 在 Notion 新建或打开一个数据库，确保它至少有一个标题（Title）列。
4. 打开数据库右上角 **··· → Connections / 连接**，添加刚创建的 integration。
5. 从数据库网址中复制 `?v=` 前面那段 32 位字符，填入 `NOTION_DATABASE_ID`。

![创建 Notion Integration](https://gitee.com/Bratea/markdown-picture/raw/master/images/thumb.png)

## 运行方式

| 命令 / 操作 | 用途 |
| --- | --- |
| 双击 `SteamToNotion.exe` | 打开交互式选择，可输入 `all`、`1 3 8-12`。 |
| `python main.py --all --dry-run` | 只预览全部游戏，不写入 Notion。 |
| `python main.py --all` | 直接同步全部游戏。 |
| `python main.py` | 列表底部手动选择游戏或范围。 |

第一次同步游戏较多时需要一段时间。中途关闭窗口也没关系：下次运行会更新已导入的游戏，并继续补齐未导入的游戏。

## 推荐的 Notion 布局

同步完成后，在数据库右上角新建 **Gallery / 图库** 视图：

1. 打开 **Layout / 布局**。
2. 把 **Card preview / 卡片预览** 设为 **Page cover / 页面封面**。
3. 显示“游玩时长”“标签”“最后游玩”等属性。
4. 按“最后游玩”降序排序，就能获得最近游玩记录。

Notion 不支持通过公开 API 自动创建或修改视图，因此这一步只需手动设置一次。



**这是我的模板导入即可**

https://app.notion.com/p/0e4bcb8502ec474cabb5353c56ca9ebb 

## 常见问题

### Steam 返回 HTTP 401

`STEAM_API_KEY` 不正确或不完整。请回到 Steam Web API Key 页面重新复制完整 Key；不要误填 Steam ID、账户名或 `RAWG_API_KEY`。

### 没有读取到游戏

确认 SteamID64 正确，且 Steam 的“游戏详情”已设为公开。

### Notion 提示 `object_not_found`、无权限或 404

在目标数据库右上角的 **Connections / 连接** 中，重新添加你的 Notion integration；随后再次检查数据库 ID。

### 有些 Notion 列为空

- “游玩时长、商店链接、发行日期、媒体评分”会由脚本填入。
- Steam 未提供 Metacritic 或完整发售日期时，对应格子会保持空白。
- “游戏状态”和“Place”是个人管理字段，脚本不会自动猜测或覆盖。

### 控制台显示游戏名有奇怪符号

这是 Windows GBK 控制台对少数字符的显示限制，不影响同步或 Notion 中的游戏名。

## 安全提醒

仓库内的 `.env` 仅是空白配置模板。请填写自己的密钥后，不要提交、截图或发送其中的真实值；若密钥曾泄露，请立即在 Steam / Notion 重新生成。

`RAWG_API_KEY` 已不再使用，可以从 `.env` 删除。
