export class IdSequence {
  private current = 0;

  next(): number {
    this.current += 1;
    return this.current;
  }
}
