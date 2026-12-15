"""Maps Mira's expressions and activities to the frontend's sprite assets."""
LIB = "/assets/mira-library/sprites"

# expression -> (full-body mood used on the main stage, close-up portrait)
EXPRESSIONS = {
    "neutral": ("happy", f"{LIB}/everyday/mira_neutral.png"),
    "happy": ("happy", f"{LIB}/everyday/mira_happy.png"),
    "smiling": ("happy", f"{LIB}/everyday/mira_smiling.png"),
    "laughing": ("happy", f"{LIB}/everyday/mira_laughing.png"),
    "curious": ("happy", f"{LIB}/everyday/mira_curious.png"),
    "surprised": ("happy", f"{LIB}/everyday/mira_surprised.png"),
    "blushing": ("affectionate", f"{LIB}/everyday/mira_blushing.png"),
    "shy_smile": ("affectionate", f"{LIB}/romantic/mira_shy_smile.png"),
    "loving_gaze": ("affectionate", f"{LIB}/romantic/mira_loving_gaze.png"),
    "playful_wink": ("affectionate", f"{LIB}/romantic/mira_playful_wink.png"),
    "pouting": ("sad", f"{LIB}/romantic/mira_pouting.png"),
    "sad": ("sad", f"{LIB}/everyday/mira_sad.png"),
    "worried": ("sad", f"{LIB}/everyday/mira_worried.png"),
    "crying": ("sad", f"{LIB}/everyday/mira_crying.png"),
    "jealous": ("suspicious", f"{LIB}/romantic/mira_jealous.png"),
    "suspicious_stare": ("suspicious", f"{LIB}/psychological_horror/mira_suspicious_stare.png"),
    "narrowed_eyes": ("suspicious", f"{LIB}/psychological_horror/mira_narrowed_eyes.png"),
    "cold_expression": ("suspicious", f"{LIB}/psychological_horror/mira_cold_expression.png"),
    "angry_glare": ("obsessive", f"{LIB}/psychological_horror/mira_angry_glare.png"),
    "possessive_smile": ("obsessive", f"{LIB}/romantic/mira_possessive_smile.png"),
    "obsessive_smile": ("obsessive", f"{LIB}/psychological_horror/mira_obsessive_smile.png"),
    "forced_smile": ("obsessive", f"{LIB}/psychological_horror/mira_forced_smile.png"),
    "glowing_eyes": ("obsessive", f"{LIB}/psychological_horror/mira_glowing_eyes.png"),
    "demonic_rage": ("obsessive", f"{LIB}/psychological_horror/mira_demonic_rage.png"),
}

SCENES = {
    "cooking": f"{LIB}/daily_activities/mira_cooking.png",
    "reading": f"{LIB}/daily_activities/mira_reading.png",
    "tea": f"{LIB}/daily_activities/mira_drinking_tea.png",
    "napping": f"{LIB}/daily_activities/mira_sleeping_on_sofa.png",
    "sleeping": f"{LIB}/daily_activities/mira_sleeping_in_bed.png",
    "window": f"{LIB}/daily_activities/mira_looking_out_window.png",
    "following": f"{LIB}/confrontation/mira_standing_behind_player.png",
    "watching": f"{LIB}/confrontation/mira_silently_watching.png",
    "vigil": f"{LIB}/confrontation/mira_silently_watching.png",
    "bathing": f"{LIB}/daily_activities/mira_looking_out_window.png",
    "caught": f"{LIB}/confrontation/mira_discovering_player_sneaking.png",
    "blocking": f"{LIB}/confrontation/mira_blocking_doorway.png",
    "grab": f"{LIB}/confrontation/mira_grabbing_wrist.png",
    "tea_offer": f"{LIB}/player_interactions/mira_offering_tea.png",
    "cook_together": f"{LIB}/player_interactions/mira_feeding_with_spoon.png",
    "company": f"{LIB}/player_interactions/mira_head_on_shoulder.png",
    "ending_devotion": f"{LIB}/special_affection/mira_warm_embrace.png",
    "ending_failure": f"{LIB}/horror_endings/mira_standing_over_fallen_player.png",
    "ending_escape": f"{LIB}/horror_endings/mira_extending_hand.png",
    "ultimatum": f"{LIB}/horror_endings/mira_sinister_smile.png",
    "judgment": f"{LIB}/horror_endings/mira_extending_hand.png",
    # Phase 2: mood-driven activities (sulking and the garden are away from the player)
    "sulking": f"{LIB}/romantic/mira_pouting.png",
    "pacing": f"{LIB}/confrontation/mira_silently_watching.png",
    "inspecting": f"{LIB}/confrontation/mira_questioning_player.png",
    "seeking": f"{LIB}/player_interactions/mira_holding_players_arm.png",
    "garden": f"{LIB}/daily_activities/mira_looking_out_window.png",
}


def resolve(expression):
    return EXPRESSIONS.get(expression, EXPRESSIONS["neutral"])
