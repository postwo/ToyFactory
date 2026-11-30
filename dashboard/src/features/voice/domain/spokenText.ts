/** 화면의 글을 소리 내어 읽기 좋게 바꿉니다. 화면 글은 그대로입니다. */
export const spokenText = (text: string): string =>
  // "1. 포도, 2. 레몬" 의 번호는 읽지 않습니다. 소수점(2.5)은 뒤에 빈칸이 없어 남습니다.
  text.replace(/(^|[\s:])\d+\.\s+(?=\S)/g, '$1').replace(/["“”]/g, '');
