import { useEffect, useRef, useState } from "react";
import "../kit.css";

export interface PictureProps {
  src: string;
  caption: string;
  kind?: "image" | "video" | undefined;
  small?: boolean | undefined;
}

const FAILED = "This picture could not be loaded. The feature may have changed since you opened it.";

export function Picture({ src, caption, kind = "image", small = false }: PictureProps) {
  const [failed, setFailed] = useState(false);
  const img = useRef<HTMLImageElement>(null);
  useEffect(() => {
    const el = img.current;
    const fail = () => setFailed(true);
    el?.addEventListener("error", fail);
    return () => el?.removeEventListener("error", fail);
  }, []);
  if (failed) {
    return <p className="k-picture-failed">{FAILED}</p>;
  }
  return (
    <figure className="k-picture" data-small={small || undefined}>
      {kind === "video" ? (
        <video src={src} controls preload="metadata" aria-label={caption} onError={() => setFailed(true)}>
          <track kind="captions" />
        </video>
      ) : (
        <img ref={img} src={src} alt={caption} loading="lazy" />
      )}
      {small ? null : <figcaption>{caption}</figcaption>}
    </figure>
  );
}
