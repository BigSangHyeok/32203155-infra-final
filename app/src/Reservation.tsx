import { useEffect, useState } from "react";
import { CheckCircle2, ChevronRight } from "lucide-react";
import { api, ApiError, eventDay, localInput, message, photo, registration, type CampusEvent, type User } from "./events";

type Props = {
  event: CampusEvent;
  user: User | null;
  booked: boolean;
  now: number;
  signIn: () => void;
  onBook: () => void;
  showBookings: () => void;
  edit: () => void;
};

export function Reservation({ event, user, booked, now, signIn, onBook, showBookings, edit }: Props) {
  const [remaining, setRemaining] = useState<number>();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const status = registration(event, now);
  const path = "events/" + event.id;
  const disabled = status === "접수 예정" || status === "접수 종료" || remaining === 0;

  useEffect(() => {
    let active = true;
    api<{ remaining: number }>(path + "/availability")
      .then(data => { if (active) setRemaining(data.remaining); })
      .catch(err => { if (active) setError(message(err)); });
    return () => { active = false; };
  }, [path, booked]);

  async function reserve() {
    if (!user) return signIn();
    if (pending) return;
    setPending(true);
    setError("");
    try {
      await api(path + "/reserve", {});
      onBook();
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) signIn();
      else setError(message(err));
    } finally {
      setPending(false);
    }
  }

  return <>
    <img className="dialog-photo" src={photo(event)} alt="" />
    <div className="detail">
      <span className="eyebrow">{event.unit} 행사</span>
      <h2 id="dialog-title">{event.title}</h2>
      <dl>
        <dt>행사일</dt><dd>{eventDay(event.event_date)}</dd>
        {event.venue && <><dt>장소</dt><dd>{event.venue}</dd></>}
        <dt>참여 대상</dt><dd>{event.audience || "전체 학생"}</dd>
        <dt>접수 기간</dt>
        <dd>{localInput(event.opens_at).replace("T", " ")} ~<br />{localInput(event.closes_at).replace("T", " ")}</dd>
        <dt>잔여 좌석</dt><dd>{remaining === undefined ? "확인 중" : remaining + "석"} / 총 {event.capacity}석</dd>
      </dl>
      {error && <p role="alert">{error}</p>}
      {booked ? <>
        <p className="success"><CheckCircle2 size={19} />예약이 확정되었습니다.</p>
        <button className="primary" onClick={showBookings}>내 예약 보기<ChevronRight size={18} /></button>
      </> : <button className="primary" onClick={reserve} disabled={disabled || pending}>
        {remaining === 0 ? "매진" : disabled ? status : pending ? "예약 중…" : "예약하기"}
      </button>}
      {user?.organizer && <button className="link" onClick={edit}>행사 수정</button>}
    </div>
  </>;
}
