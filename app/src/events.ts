export const units = ["학교", "단과대", "학과"];

export type CampusEvent = {
  id: number;
  title: string;
  unit: string;
  venue: string;
  audience: string;
  event_date: string;
  opens_at: string;
  closes_at: string;
  capacity: number;
};

export type User = { username: string; organizer: boolean };
export type Booking = Pick<CampusEvent, "id" | "title">;

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export async function api<T>(path: string, body?: object, method = "POST"): Promise<T> {
  const response = await fetch("/api/" + path, body === undefined ? {} : {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    const problem = await response.json().catch(() => ({}));
    const errors: Record<number, string> = {
      400: "입력한 항목과 접수 기간을 확인해 주세요.",
      401: path === "login" ? "아이디와 비밀번호를 확인해 주세요." : "다시 로그인해 주세요.",
      403: "신청 대상이나 권한을 확인해 주세요.",
      404: "행사를 찾을 수 없습니다.",
      409: path === "register" ? "이미 사용 중인 아이디입니다." : "행사 정원과 수정 권한을 확인해 주세요.",
    };
    throw new ApiError(response.status, problem.error || errors[response.status] || "잠시 후 다시 시도해 주세요.");
  }
  return response.json();
}

export function message(error: unknown) {
  return error instanceof ApiError ? error.message : "연결 상태를 확인하고 다시 시도해 주세요.";
}

export function photo(event: Booking) {
  const categories: [RegExp, string][] = [
    [/페스티벌|축제/, "festival"],
    [/영화|시네마/, "cinema"],
    [/도자|도예/, "ceramics"],
    [/릴레이|체육|달리기/, "track"],
    [/전시|미술/, "gallery"],
    [/콘서트|공연|음악/, "acoustic"],
    [/취업|강연|토크/, "career"],
    [/AI|코딩|프로그래밍/i, "coding"],
  ];
  const file = categories.find(([pattern]) => pattern.test(event.title))?.[1] ?? "campus";
  return "/photos/" + file + ".webp";
}

export function eventDay(day: string) {
  const weekday = "일월화수목금토"[new Date(day + "T12:00:00").getDay()];
  return day.replaceAll("-", ". ") + " (" + weekday + ")";
}

// PostgreSQL prints whole-hour offsets as +09, which browsers need as +09:00.
export function instant(value: string) {
  return new Date(value.replace(" ", "T").replace(/([+-]\d\d)$/, "$1:00"));
}

export function localInput(value: string) {
  const date = instant(value);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}

export function registration(event: CampusEvent, now: number) {
  const closes = instant(event.closes_at).getTime();
  if (now < instant(event.opens_at).getTime()) return "접수 예정";
  if (now > closes) return "접수 종료";
  if (closes - now <= 48 * 3600000) return "마감 임박";
  return "접수 중";
}
