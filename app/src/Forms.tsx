import { useState, type FormEvent } from "react";
import { api, localInput, message, units, type User, type CampusEvent } from "./events";

export function SignIn({ complete }: { complete: (user: User) => void }) {
  const [register, setRegister] = useState(false);
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const title = register ? "학생 가입" : "로그인";

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (pending) return;
    setPending(true);
    setError("");
    try {
      const data = Object.fromEntries(new FormData(e.currentTarget));
      complete(await api<User>(register ? "register" : "login", data));
    } catch (err) {
      setError(message(err));
    } finally {
      setPending(false);
    }
  }

  return <form className="form" onSubmit={submit}>
    <h2 id="dialog-title">{title}</h2>
    <label>아이디<input autoComplete="username" name="username" required maxLength={40} /></label>
    <label>비밀번호<input type="password" name="password" required maxLength={128}
      minLength={register ? 10 : 1} placeholder={register ? "10자 이상" : ""}
      autoComplete={register ? "new-password" : "current-password"} /></label>
    {register && <label>학과<input name="department" required maxLength={60} placeholder="예) 소프트웨어학과" /></label>}
    {error && <p role="alert">{error}</p>}
    <button className="primary" disabled={pending}>{pending ? "확인 중…" : title}</button>
    <button type="button" className="link" disabled={pending}
      onClick={() => { setRegister(!register); setError(""); }}>
      {register ? "기존 아이디로 로그인" : "처음이라면 학생 가입"}
    </button>
  </form>;
}

type EditorProps = { event?: CampusEvent; saved: () => void };

export function EventEditor({ event, saved }: EditorProps) {
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (pending) return;
    const data = Object.fromEntries(new FormData(e.currentTarget));
    setPending(true);
    try {
      for (const key of ["opens_at", "closes_at"]) {
        data[key] = new Date(String(data[key])).toISOString();
      }
      await api(event ? "events/" + event.id : "events", data, event ? "PUT" : "POST");
      saved();
    } catch (err) {
      setError(message(err));
    } finally {
      setPending(false);
    }
  }

  return <form className="form" onSubmit={submit}>
    <h2 id="dialog-title">{event ? "행사 수정" : "행사 등록"}</h2>
    <label>행사명<input required name="title" maxLength={100} defaultValue={event?.title} /></label>
    <div className="pair">
      <label>주최 단위<select name="unit" defaultValue={event?.unit}>
        {units.map(unit => <option key={unit}>{unit}</option>)}
      </select></label>
      <label>정원<input type="number" name="capacity" required min="1" max="100000" defaultValue={event?.capacity} /></label>
    </div>
    <label>참여 학과<input name="audience" placeholder="비워 두면 전체 학생" maxLength={60} defaultValue={event?.audience} /></label>
    <label>장소<input name="venue" maxLength={100} defaultValue={event?.venue} /></label>
    <label>행사 날짜<input type="date" name="event_date" required defaultValue={event?.event_date} /></label>
    <label>접수 시작<input type="datetime-local" name="opens_at" required defaultValue={event && localInput(event.opens_at)} /></label>
    <label>접수 종료<input type="datetime-local" name="closes_at" required defaultValue={event && localInput(event.closes_at)} /></label>
    {error && <p role="alert">{error}</p>}
    <button className="primary" disabled={pending}>저장</button>
  </form>;
}
