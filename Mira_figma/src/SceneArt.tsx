// Shows a Mira library sprite by cropping its cell out of the original (opaque) source sheet.
// The cut-out PNGs lost most of Mira's black dress to background removal, so on this dark UI they
// looked like floating heads. The source sheets keep the full art on a matching dark background.

const SHEETS: Record<string, { file: string; cols: number; rows: number; names: string[] }> = {
  everyday: { file: "01_everyday", cols: 4, rows: 3, names: ["neutral", "happy", "smiling", "laughing", "blushing", "embarrassed", "curious", "confused", "surprised", "worried", "sad", "crying"] },
  romantic: { file: "02_romantic", cols: 3, rows: 3, names: ["shy_smile", "loving_gaze", "playful_wink", "pouting", "jealous", "clingy", "longing", "possessive_smile", "deeply_blushing"] },
  psychological_horror: { file: "03_psychological_horror", cols: 3, rows: 3, names: ["suspicious_stare", "narrowed_eyes", "forced_smile", "cold_expression", "angry_glare", "obsessive_smile", "threatening_expression", "glowing_eyes", "demonic_rage"] },
  player_interactions: { file: "04_player_interactions", cols: 3, rows: 3, names: ["feeding_with_spoon", "offering_food", "holding_hands", "hugging", "embracing_from_behind", "head_on_shoulder", "touching_cheek", "offering_tea", "holding_players_arm"] },
  daily_activities: { file: "05_daily_activities", cols: 3, rows: 3, names: ["sleeping_in_bed", "sleeping_on_sofa", "reading", "drinking_tea", "cooking", "preparing_food", "looking_out_window", "relaxing_on_sofa", "taking_a_nap"] },
  confrontation: { file: "06_confrontation", cols: 3, rows: 3, names: ["discovering_player_sneaking", "blocking_doorway", "questioning_player", "grabbing_wrist", "pointing_accusingly", "standing_behind_player", "angry_confrontation", "disappointed_stare", "silently_watching"] },
  horror_endings: { file: "07_horror_endings", cols: 3, rows: 3, names: ["approaching_ominously", "extending_hand", "supernatural_transformation", "sinister_smile", "reaching_toward_camera", "standing_over_fallen_player", "unsettling_embrace", "cold_after_betrayal", "final_death_scene"] },
  special_affection: { file: "08_special_affection", cols: 3, rows: 2, names: ["warm_embrace", "cuddling_on_sofa", "head_on_players_lap", "holding_players_face", "sleeping_beside_player", "affectionate_back_hug"] },
};
const SHEET_W = 1280;
const SHEET_H = 960;

export function sheetCell(path: string) {
  const m = /\/sprites\/([a-z_]+)\/mira_([a-z_]+)\.png$/.exec(path);
  if (!m) return null;
  const sheet = SHEETS[m[1]];
  const index = sheet?.names.indexOf(m[2]) ?? -1;
  if (!sheet || index < 0) return null;
  return { sheet, col: index % sheet.cols, row: Math.floor(index / sheet.cols) };
}

export default function SceneArt({ src, className }: { src: string; className: string }) {
  const cell = sheetCell(src);
  if (!cell) return <img className={className} src={src} alt="" />;
  const { sheet, col, row } = cell;
  return (
    <div
      className={`${className} scene-art`}
      role="img"
      aria-label={src.split("/").pop()?.replace(/^mira_|\.png$/g, "").replace(/_/g, " ")}
      style={{
        aspectRatio: `${SHEET_W / sheet.cols} / ${SHEET_H / sheet.rows}`,
        backgroundImage: `url(/assets/mira-library/source-sheets/${sheet.file}.png)`,
        backgroundSize: `${sheet.cols * 100}% ${sheet.rows * 100}%`,
        backgroundPosition: `${(col / (sheet.cols - 1)) * 100}% ${(row / (sheet.rows - 1)) * 100}%`,
      }}
    />
  );
}
