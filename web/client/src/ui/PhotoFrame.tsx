// `_apply_photo_to_label`: the stored photo cropped to fill, or a placeholder
// that suits the surface it is on. A frame too small to say "No photo on
// file", the inspector's is 46 pixels, shows the person's initials, since a
// clipped "o phot on file" is worse than nothing.

import { photoUrl } from "../api";
import { initials } from "../canvas/scene";

export function PhotoFrame({ name, hasPhoto, version, width, height, paper = false }: {
  name: string;
  hasPhoto: boolean;
  version?: number | null;
  /** In CSS pixels. */
  width: number;
  height: number;
  paper?: boolean;
}) {
  const style = { width, height };
  const small = width < 60;
  if (hasPhoto) {
    return (
      <img className={`photo-frame filled ${paper ? "paper" : ""}`} style={style}
        src={photoUrl(name, version)} alt={`Photograph of ${name}`} />
    );
  }
  return (
    <div className={`photo-frame empty ${paper ? "paper" : ""} ${small ? "small" : ""}`}
      style={style} aria-label={`No photo on file for ${name}`}>
      {small ? initials(name) : <>No photo<br />on file</>}
    </div>
  );
}
