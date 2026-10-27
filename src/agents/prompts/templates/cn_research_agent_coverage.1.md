---
name: cn_research_agent_coverage
version: 1
variables: ["required_tools"]
leading_newline: true
created_at: "2026-10-26"
description: "复合请求点名必须成功调用的工具；顺序交给模型，但覆盖不足不得下最终结论"
---

EXECUTION COVERAGE: This composite request requires successful calls to {{required_tools}}. Decide the order yourself, but do not provide a final conclusion before every required surface has a tool result. If one fails, explain the gap and let validation block it.
