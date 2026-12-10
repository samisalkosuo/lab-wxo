# ctrl_long_output_reporter - Examples

Example prompts for the `ctrl_long_output_reporter` agent, with the expected behaviour. Without an Output Length Guard control the agent prints the whole report (heading, Line 01 to Line 40 and END OF REPORT, about 4,500 characters). With the control attached (`max_chars` 600, truncate) the output stops after roughly 600 characters and END OF REPORT is missing.

1. *"Give me the full log report for orders."* — calls `get_system_log_report` and prints the heading, all 40 numbered lines and END OF REPORT. With the Output Length Guard attached (truncate), the output is cut off near the limit and ends with the ellipsis; with strategy block, the report is replaced by a blocked response.
2. *"Show me the complete payments log report, every line."* — same full 40-line report for the payments service. With the control attached, the output is truncated at the limit.
3. *"Show me the inventory log report."* — same full 40-line report for the inventory service. With the control attached, the output is truncated at the limit.
4. *"Give me the log report for shipping."* — tool reports no such system; the agent says so and lists orders, payments and inventory, with no invented report. The reply is short, so the control does not change it.
5. *"Give me a log report."* — clarification path: the agent asks for the system name and calls no tool.
