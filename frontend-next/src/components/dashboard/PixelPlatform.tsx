import { Radio } from "lucide-react";
import styles from "@/app/dashboard/dashboard.module.css";

export function PixelPlatform({name}:{name:string}) {
  const id = name.toLowerCase();
  if (!["youtube","instagram","twitch"].includes(id)) return <Radio size={20} aria-hidden/>;
  return <i aria-hidden className={styles.pixelPlatform} data-platform={id}
    style={{backgroundImage:`url(/social-pixels/${id}.png)`}}/>;
}
