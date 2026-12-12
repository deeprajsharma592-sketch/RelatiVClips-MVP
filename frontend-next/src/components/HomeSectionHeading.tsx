import styles from "./HomeSectionHeading.module.css";

type Props = { id: string; lead: string; accent: string };

export default function HomeSectionHeading({ id, lead, accent }: Props) {
  return (
    <h2 id={id} className={styles.heading}>
      {lead}{" "}
      <span>
        {accent}
        <svg aria-hidden="true" viewBox="0 0 170 19" fill="none">
          <path
            d="M3 14C44 3 108 1 166 7C121 5 78 10 54 16"
            stroke="currentColor"
            strokeWidth="5"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </span>
    </h2>
  );
}
