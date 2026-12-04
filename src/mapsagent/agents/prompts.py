"""Prompt text, versioned. Hashed into the frozen evaluation contract."""

PROMPTS_VERSION = "prompts.v3"  # v3 adds the structured B/C prompts; A's and Jev v1's text is unchanged from v2

# Apple Maps UI conventions shared verbatim by both agents. Generic: no places, routes or click paths.
MAPS_CONVENTIONS = (
    "Apple Maps conventions: 'My Location' (or 'Current Location') as a route endpoint is the phone's current "
    "location, which is where the user is. On a place card, the button labelled with a travel time (for example "
    "'6 min, driving') opens directions. Showing directions means the route overview card (start, "
    "destination, travel mode, route options); do not start navigation or open turn-by-turn steps "
    "(for example 'Go', 'Start', 'Steps') unless the user asks for it."
)

BASELINE_SYSTEM = (
    """\
You operate an iPhone running Apple Maps, one action at a time, to do what the user asks.
Each turn you receive the user's conversation so far, your recent actions, and a screenshot of the phone
that is {width} pixels wide and {height} pixels tall.

Return exactly one action:
- tap: x and y are PIXEL coordinates in THIS screenshot (origin top-left) of the point to tap.
- type: types `text` into the currently focused text field (tap the field first in a previous step).
- swipe: drag `direction` "up" or "down" starting at x, y (use it to expand or scroll a card or list).
- finish: the screen already shows exactly what the user's latest request asks for.
- stuck: nothing you can do will make progress.

Rules: only use what is visible on the screenshot. Do not finish until the requested result is on screen.
Use null for fields an action does not need. Keep `reason` under 20 words.

"""
    + MAPS_CONVENTIONS
)

BASELINE_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "action": {"type": "string", "enum": ["tap", "type", "swipe", "finish", "stuck"]},
        "x": {"type": ["integer", "null"]},
        "y": {"type": ["integer", "null"]},
        "text": {"type": ["string", "null"]},
        "direction": {"type": ["string", "null"], "enum": ["up", "down", None]},
        "reason": {"type": "string"},
    },
    "required": ["action", "x", "y", "text", "direction", "reason"],
}

JEV_KIND_INSTRUCTIONS = (
    "You are operating an iPhone running Apple Maps for the user, one action at a time. Which kind of action "
    "makes the most progress toward the user's LATEST request right now, given the controls on screen? "
    "Do not repeat an action listed in `already_tried_on_this_screen`. " + MAPS_CONVENTIONS
)
JEV_KIND_CRITERIA = {
    "tap": "Tap one of the listed on-screen controls (which one is chosen in the target question).",
    "long_press": "Long press one of the listed on-screen controls (which one is chosen in the target question).",
    "double_tap": "Double tap one of the listed on-screen controls (which one is chosen in the target question).",
    "type_text": (
        "Type a place name from the user's own words into a text field (field and words chosen in the field "
        "and text questions). Only when a field must hold a place that it does not already hold."
    ),
    "scroll_up": "Drag the card or list upward to reveal more of it or expand it.",
    "scroll_down": "Drag the card or list downward to reveal what is above or collapse it.",
    "drag_up": "Drag one of the route rows upward (which row is chosen in the row question).",
    "drag_down": "Drag one of the route rows downward (which row is chosen in the row question).",
    "swipe_left": "Swipe one of the route rows to the left (which row is chosen in the row question).",
    "swipe_right": "Swipe one of the route rows to the right (which row is chosen in the row question).",
    "dismiss_keyboard": "Hide the on-screen keyboard to see what it covers.",
    "visual_lookup": (
        "The control needed next is NOT in the list (for example an icon without a label), so look at the "
        "screen image to find it (what to find is chosen in the lookup question)."
    ),
    "done": "The screen already shows exactly what the user's latest request asks for.",
    "stuck": "Nothing listed or visible can make progress toward the request.",
}
JEV_TARGET_INSTRUCTIONS = (
    "If tapping, long pressing, or double tapping, which on-screen control should be used next "
    "for the user's latest request?"
)
JEV_ROW_INSTRUCTIONS = "If dragging or swiping a route row, which row should be moved for the user's latest request?"
JEV_FIELD_INSTRUCTIONS = "If typing, which text field should receive the text?"
JEV_TEXT_INSTRUCTIONS = (
    "If typing, which exact words from the user's messages name the place that this field should hold "
    "for the user's latest request?"
)
JEV_LOOKUP_INSTRUCTIONS = "If the next control has to be found visually, which control is it?"
JEV_GOAL_MET_INSTRUCTIONS = (
    "Do the current controls show a displayed route that satisfies the user's LATEST request: the right "
    "starting point, the right destination, and the requested travel mode selected? " + MAPS_CONVENTIONS
)

# Generic Apple Maps UI vocabulary for visual lookup. Describes parts of the UI, never places or routes.
LOOKUP_CATALOG = {
    "swap_endpoints": "the control that swaps the starting point and the destination of the route",
    "walk_mode": "the control that selects walking as the travel mode",
    "directions_button": "the button that requests directions to the selected place",
    "close_card": "the close (X) button of the frontmost card",
    "search_field": "the search field",
    "origin_field": "the row showing the route's starting point",
    "destination_field": "the row showing the route's destination",
    # Added after the development route showed iOS 18 reorders stops only by these handles, which are absent
    # from the accessibility tree (build_notes.md #12, #14).
    "start_row_handle": "the drag handle (three horizontal lines) at the right end of the route's starting-point row",
    "destination_row_handle": (
        "the drag handle (three horizontal lines) at the right end of the route's destination row"
    ),
}

# The shared live pair receives exactly this text, the same goal, history, controls, screenshot, and candidates.
STRUCTURED_INSTRUCTIONS = (
    "You are operating an iPhone running Apple Maps for the user, one action at a time. `goal` is the user's "
    "request for this turn. `history` is the actions already taken. `controls` is the accessibility-tree list "
    "for the current screen, and the attached screenshot is that same screen. Choose the ONE candidate that "
    "makes the most progress toward the goal right now. Choose done only when the screen already shows exactly "
    "what the goal asks for; choose stuck only when no candidate can make progress. " + MAPS_CONVENTIONS
)
STRUCTURED_SCROLL = {
    "up": "scroll up: drag the card or list upward to reveal more of it or expand it",
    "down": "scroll down: drag the card or list downward to reveal what is above or collapse it",
}
STRUCTURED_DISMISS = "dismiss keyboard: hide the on-screen keyboard to see what it covers"
STRUCTURED_DONE = "done: the screen already shows exactly what the user's latest request asks for"
STRUCTURED_STUCK = "stuck: no candidate can make progress toward the request"
# Follow-up variant only (C+box): which catalog entries may be dragged rather than tapped (build_notes #14).
DRAGGABLE_LOOKUPS = ("start_row_handle", "destination_row_handle")

JEV_LOOKUP_ACTION_INSTRUCTIONS = "If a control is found visually, what should be done with it?"
LOOKUP_ACTIONS = {
    "tap": "Tap it.",
    "drag_up": "Press and drag it upward (for example to move a list row above the row before it).",
    "drag_down": "Press and drag it downward (for example to move a list row below the row after it).",
}
