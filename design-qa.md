# AI 研究工作台视觉验收

- reference:
  - `C:\Users\dazhu\AppData\Local\Temp\codex-clipboard-b7efb558-cd8c-462f-a07a-03d10e81d12e.png`
  - `C:\Users\dazhu\AppData\Local\Temp\codex-clipboard-44bb6219-6ede-47d5-a756-946c7b205e40.png`
- local preview: `http://127.0.0.1:8000/demo#research`
- desktop viewport: `1440 × 900`
- mobile viewport: `390 × 844`

## Checked

- 老李诊股与五维分析在桌面端双栏并列，卡片、输入框和主要按钮无溢出或遮挡。
- 老李回答区域使用 17px 字号、1.8 行高和自然段间距，承接参考内容的长文阅读密度。
- 五维分析使用独立卡片，不直接展示 JSON、转义字符串或内部 Skill 指令。
- 移动端切换为单列，两个主按钮宽度均为 321.6px，页面 `scrollWidth` 等于 `clientWidth`，无横向滚动。
- 移动端快捷切换、底部导航、输入框和回答区域无重叠。
- 消费者界面未展示“未实现”“未接通”“联网待配置”或后台补证说明。

final result: passed
