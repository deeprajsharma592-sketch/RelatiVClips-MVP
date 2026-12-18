import Image from "next/image";
import styles from "./BestForCreators.module.css";

interface Creator {
  name: string;
  subscribers: string;
  avatar: string;
}

const CREATORS: Creator[] = [
  { name: "TOGI", subscribers: "1.5M subscribers", avatar: "/creators/togi.jpg" },
  { name: "SteveWillDoIt", subscribers: "1.9M subscribers", avatar: "/creators/stevewilldoit.jpg" },
  { name: "TJR", subscribers: "1.8M subscribers", avatar: "/creators/tjr.jpg" },
  { name: "IShowSpeed", subscribers: "63.9M subscribers", avatar: "/creators/ishowspeed.jpg" },
  { name: "Kai Cenat", subscribers: "8.3M subscribers", avatar: "/creators/kaicenat.jpg" },
  { name: "MrBeast", subscribers: "531M subscribers", avatar: "/creators/mrbeast.jpg" },
  { name: "Adin Ross", subscribers: "4.7M subscribers", avatar: "/creators/adinross.jpg" },
  { name: "PewDiePie", subscribers: "111M subscribers", avatar: "/creators/pewdiepie.jpg" },
  { name: "Mark Rober", subscribers: "88.7M subscribers", avatar: "/creators/markrober.jpg" },
  { name: "Alex Hormozi", subscribers: "4.7M subscribers", avatar: "/creators/alexhormozi.jpg" },
  { name: "Andrew Huberman", subscribers: "8.1M subscribers", avatar: "/creators/huberman.jpg" },
  { name: "The Diary Of A CEO", subscribers: "22.5M subscribers", avatar: "/creators/diaryofaceo.jpg" },
];

function CreatorRow({ hidden = false }: { hidden?: boolean }) {
  return (
    <div className={styles.half} aria-hidden={hidden || undefined}>
      {CREATORS.map((creator) => (
        <div key={creator.name} className={styles.pill}>
          <Image
            src={creator.avatar}
            alt=""
            width={40}
            height={40}
            className={styles.avatar}
            loading="lazy"
          />
          <span className={styles.text}>
            <span className={styles.name}>{creator.name}</span>
            <span className={styles.subs}>{creator.subscribers}</span>
          </span>
        </div>
      ))}
    </div>
  );
}

export default function BestForCreators() {
  return (
    <section aria-label="Creators RelatiV is best for" className={styles.section}>
      <p className={styles.label}>Best for</p>
      <div className={styles.marquee}>
        <div className={styles.track}>
          <CreatorRow />
          <CreatorRow hidden />
        </div>
      </div>
    </section>
  );
}
