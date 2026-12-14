# OpenClaw action coverage

One Frame completed all 38 actions advertised by the OpenClaw 2026.12.11 Linux worker on WSL2 x86-64. [The test](actions.py) compares the actual action names with the worker's declaration and fails on a missing action, a refused operation or a failed check. It runs with DISPLAY unset, native Wayland GTK 3, Chromium using Ozone Wayland and a loopback-only test page. The nine browser actions use the opt-in Playwright path. The plugin combines CUA SDK 0.37.0 with compositor focus, pointer input, grim capture and Pillow cropping.

Each row describes one tested case. This is coverage of the action names, not every parameter, application or display backend. The test speaks directly to the worker in a disposable profile. It does not exercise a model or the gateway's interactive approval flow.

| Action | Observed result |
| --- | --- |
| screenshot | The screen snapshot returned PNG data and a frame reference. |
| left_click | GTK received button 1. |
| right_click | GTK received button 3. |
| middle_click | GTK received button 2. |
| double_click | GTK received two left presses. |
| triple_click | GTK received three left presses. |
| mouse_move | The cursor reached (250, 200). |
| left_click_drag | GTK recorded left press, movement and release. |
| left_mouse_down | A window-targeted press reached the drawing area. |
| left_mouse_up | A separate release reached the drawing area. |
| scroll | The drawing area received a scroll event. |
| type | The entry contained the inserted string. |
| key | Return activated the entry. |
| list_apps | A unique desktop entry appeared with an app reference. |
| list_windows | The GTK window appeared by title. |
| get_accessibility_tree | Desktop discovery returned the fixture PID. |
| get_cursor_position | The compositor reported the expected cursor coordinates. |
| get_window_state | A window image and a text element reference were returned. |
| launch_app | A new Yad window appeared with the expected title and executable. |
| kill_app | The uniquely identified test window disappeared. |
| bring_to_front | The GTK fixture became the active PID. |
| set_value | The entry reported SET through its changed signal. |
| zoom | The returned crop was narrower than the window image. |
| get_browser_state | The new Chromium window bound to a page with live control references. |
| browser_prepare | A new isolated Chromium window appeared with the returned title. |
| browser_navigate | The local server received the page request. |
| browser_click | A click handler called the fixture server. |
| browser_type | The input handler sent the typed value to the fixture server. |
| browser_dialog | The test inspected and accepted an alert and checked that it closed. |
| browser_set_input_files | The page read back the bytes of the earlier download. |
| browser_download | An eight-byte file was captured as an execution-scoped handle. |
| browser_pointer | The hover handler called the fixture server. |
| escalate_scope | The worker returned its effective scope. This Linux implementation queries state and grants no additional access. |
| get_recording_state | The worker reported an active recording. |
| start_recording | A trajectory recording started with video disabled. |
| stop_recording | The recording returned a replayable resource handle. |
| replay_trajectory | The GTK entry contained QQ after recording and QQQQ after replay of type_text. |
| invoke_menu | The Test → Mark menu item emitted its activation signal. |

The browser tests also reject a stale observation and an unknown file handle. The 38 names belong to OpenClaw. Hermes has its own smaller interface. Native pointer events go directly to the seat and are outside the CUA trajectory. In a separate Return-key trial CUA reported success without a second GTK activation. Only the text replay has a verified application effect. Video recording remains untested.

[Run these tests](README.md) · [Configure the plugins and web panels](../../plugins/README.md)
