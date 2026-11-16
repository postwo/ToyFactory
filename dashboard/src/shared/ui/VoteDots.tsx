interface VoteDotsProps {
  readonly count: number;
  readonly total?: number;
}

export function VoteDots({ count, total = 10 }: VoteDotsProps) {
  return (
    <div className="votes">
      {Array.from({ length: total }, (_, i) => (
        <i key={i} className={i < count ? 'v' : undefined} />
      ))}
    </div>
  );
}
