# Chinese Localization QA Report

- Input: `sample_bilingual.csv`
- Segments checked: **42**
- Segments with issues: **25** (clean: 17)
- Total issues: **33** (critical 9 · major 15 · minor 9)

> Automated pre-check only. Every flag is a candidate for a human native reviewer; meaning, tone and fluency still need human review.

## Issues by type

| Type | Count |
|---|---:|
| `number_mismatch` | 5 |
| `terminology_forbidden` | 5 |
| `terminology_missing` | 5 |
| `punctuation_halfwidth` | 3 |
| `placeholder_mismatch` | 2 |
| `duplicate_source_inconsistent` | 2 |
| `length_anomaly` | 2 |
| `punctuation_quotes` | 1 |
| `traditional_characters` | 1 |
| `empty_translation` | 1 |
| `untranslated` | 1 |
| `currency_mismatch` | 1 |
| `url_mismatch` | 1 |
| `punctuation_ellipsis` | 1 |
| `punctuation_missing_end` | 1 |
| `repeated_text` | 1 |

## Issue list

| ID | Type | Severity | Source (EN) | Target (ZH) | Detail | Suggested fix |
|---|---|---|---|---|---|---|
| promo-002 | `number_mismatch` | critical | Save 20% on your first order today. | 今天首单立省15%。 | Number mismatch (source numbers not found in target: 20; target numbers not in source: 15). | Verify every figure against the source, including dates, percentages and amounts. |
| checkout-004 | `number_mismatch` | critical | Total: $49.99, including taxes and fees. | 总计：44.99美元（含税费）。 | Number mismatch (source numbers not found in target: 49.99; target numbers not in source: 44.99). | Verify every figure against the source, including dates, percentages and amounts. |
| promo-006 | `number_mismatch` | critical | The offer ends on October 10, 2026. | 优惠将于2026年10月1日结束。 | Number mismatch (source numbers not found in target: 10; target numbers not in source: 1). | Verify every figure against the source, including dates, percentages and amounts. |
| checkout-008 | `terminology_forbidden` | major | Go to checkout to complete your purchase. | 前往结算台完成购买。 | Forbidden rendering “结算台” used for “checkout”. | Use the approved term “结账”. |
| checkout-008 | `terminology_missing` | major | Go to checkout to complete your purchase. | 前往结算台完成购买。 | Approved term “结账” for “checkout” not found in target. | Use “结账” consistently, or update the glossary if a different rendering was agreed. |
| ui-009 | `terminology_forbidden` | major | Change your language in Settings. | 在设定中更改语言。 | Forbidden rendering “设定” used for “settings”. | Use the approved term “设置”. |
| ui-009 | `terminology_missing` | major | Change your language in Settings. | 在设定中更改语言。 | Approved term “设置” for “settings” not found in target. | Use “设置” consistently, or update the glossary if a different rendering was agreed. |
| account-011 | `terminology_forbidden` | major | Update your account email address. | 更新您的帐户电子邮箱。 | Forbidden rendering “帐户” used for “account”. | Use the approved term “账户”. |
| account-011 | `terminology_missing` | major | Update your account email address. | 更新您的帐户电子邮箱。 | Approved term “账户” for “account” not found in target. | Use “账户” consistently, or update the glossary if a different rendering was agreed. |
| order-012 | `punctuation_halfwidth` | minor | Thank you for your order, we will ship it soon. | 感谢您的订单, 我们会尽快发货。 | Half-width punctuation in Chinese text: ,→，. | Use full-width Chinese punctuation (，。；：？！) in Chinese sentences. |
| ui-013 | `punctuation_quotes` | minor | Click "Confirm" to continue (required). | 点击"确认"继续（必填）。 | Straight English quotes around Chinese text. | Use Chinese quotes “……” (or 《》 for titles). |
| order-014 | `traditional_characters` | major | Please check your order status in the app. | 請在應用程式中查看訂單狀態。 | Traditional Chinese character(s) in Simplified target: 單→单, 態→态, 應→应, 狀→状, 訂→订, 請→请. | Replace with the Simplified forms shown; check the whole file for a Traditional-source copy-paste. |
| auth-015 | `empty_translation` | critical | Enter the verification code we sent you. |  | Target is empty while source has content. | Translate this segment or confirm it is intentionally blank. |
| auth-016 | `untranslated` | critical | Your password has been changed. | Your password has been changed. | Target is identical to the English source. | Provide the Simplified Chinese translation. |
| msg-017 | `placeholder_mismatch` | critical | Hello {name}, you have {count} new messages. | 您好，您有新的消息，请及时查看。 | Placeholder/tag mismatch (missing in target: {name}, {count}). | Restore placeholders exactly as in the source; a broken placeholder can crash the UI or drop user data. |
| msg-018 | `placeholder_mismatch` | critical | Welcome back %s! Your balance is %d points. | 欢迎回来！您的积分余额为%d分。 | Placeholder/tag mismatch (missing in target: %s). | Restore placeholders exactly as in the source; a broken placeholder can crash the UI or drop user data. |
| cart-020 | `duplicate_source_inconsistent` | major | Add to cart | 加入购物车 | Same source translated differently across segments cart-020, cart-021: 加入购物车 / 添加到购物篮. | Pick one approved rendering and apply it everywhere (or document why context requires a difference). |
| cart-021 | `duplicate_source_inconsistent` | major | Add to cart | 添加到购物篮 | Same source translated differently across segments cart-020, cart-021: 加入购物车 / 添加到购物篮. | Pick one approved rendering and apply it everywhere (or document why context requires a difference). |
| cart-021 | `terminology_forbidden` | major | Add to cart | 添加到购物篮 | Forbidden rendering “购物篮” used for “cart”. | Use the approved term “购物车”. |
| cart-021 | `terminology_missing` | major | Add to cart | 添加到购物篮 | Approved term “购物车” for “cart” not found in target. | Use “购物车” consistently, or update the glossary if a different rendering was agreed. |
| auth-024 | `length_anomaly` | minor | If you forget your password, you can reset it by following the link in the email we send to your registered address. | 忘记密码可重置。 | Target is much shorter than expected (target/source character ratio 0.08, expected roughly 0.18–1.40). | Check for omitted content, added explanations, or a misaligned segment pair. |
| ui-025 | `length_anomaly` | minor | Please wait while we load your data. | 请您稍等片刻，我们正在为您努力加载您的全部数据信息，加载完成之后页面会自动刷新显示出来，请不要重复点击按钮，也不要关闭当前页面。 | Target is much longer than expected (target/source character ratio 2.13, expected roughly 0.18–1.40). | Check for omitted content, added explanations, or a misaligned segment pair. |
| plan-027 | `currency_mismatch` | major | The premium plan costs $12 per month. | 高级套餐每月12元。 | Source uses USD ($) but no matching currency marker in target. | Keep the USD ($) amount explicit (e.g. add the currency name); do not silently convert or drop the currency. |
| team-029 | `number_mismatch` | critical | You can invite up to ten team members. | 您最多可以邀请八名团队成员。 | Number mismatch (source numbers not found in target: 10; target numbers not in source: 8). | Verify every figure against the source, including dates, percentages and amounts. |
| help-031 | `url_mismatch` | major | Visit https://example.com/help for more information. | 访问 https://example.com/support 获取更多信息。 | URL/email mismatch. Source: ['https://example.com/help']; target: ['https://example.com/support']. | Copy URLs and email addresses exactly; do not translate them. |
| ui-033 | `punctuation_ellipsis` | minor | Loading your dashboard, please wait... | 正在加载您的仪表盘，请稍候... | Three dots (...) used as ellipsis in Chinese text. | Use the Chinese ellipsis ……. |
| ui-033 | `punctuation_halfwidth` | minor | Loading your dashboard, please wait... | 正在加载您的仪表盘，请稍候... | Half-width punctuation in Chinese text: .→。. | Use full-width Chinese punctuation (，。；：？！) in Chinese sentences. |
| ui-033 | `punctuation_missing_end` | minor | Loading your dashboard, please wait... | 正在加载您的仪表盘，请稍候... | Source is a full sentence but target has no sentence-final punctuation. | End the Chinese sentence with 。！ or ？ as appropriate. |
| points-036 | `number_mismatch` | critical | You have earned 1,250 points this year. | 您今年已获得12500积分。 | Number mismatch (source numbers not found in target: 1250; target numbers not in source: 12500). | Verify every figure against the source, including dates, percentages and amounts. |
| refund-038 | `terminology_forbidden` | major | Refunds are processed within 14 days. | 退钱将在14天内处理。 | Forbidden rendering “退钱” used for “refund”. | Use the approved term “退款”. |
| refund-038 | `terminology_missing` | major | Refunds are processed within 14 days. | 退钱将在14天内处理。 | Approved term “退款” for “refund” not found in target. | Use “退款” consistently, or update the glossary if a different rendering was agreed. |
| order-040 | `repeated_text` | minor | Your order has been confirmed and is being prepared. | 您的订单已确认确认，正在准备中。 | Repeated text “确认确认” in target. | Remove the duplication if it is a copy-paste error. |
| pay-042 | `punctuation_halfwidth` | minor | Payment failed. Please try another card. | 付款失败.请尝试使用其他银行卡。 | Half-width punctuation in Chinese text: .→。. | Use full-width Chinese punctuation (，。；：？！) in Chinese sentences. |
