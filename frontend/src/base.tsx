import {
  createContext,
  useContext,
  useState,
  useEffect,
  type ReactNode,
} from "react";
import { ArrowDownToLine, X } from "lucide-react";
export type Obj = Record<string, any>;
export type Item = Obj & {
  id: number;
  uid: string;
  city: string;
  kind: string;
  deal: string;
  title: string;
  area: number;
  price: number | null;
  rate: number | null;
  archived: boolean;
};
export type Store = {
  items: Item[];
  labels: Record<string, string>;
  photos: Obj[];
  providers: Record<string, Obj>;
  ops: Obj[];
  reload: () => Promise<void>;
  note: (s: string) => void;
};
export const Context = createContext<Store>(null!);
export const useStore = () => useContext(Context);
export const num = (v: any) =>
  v == null || v === ""
    ? "—"
    : Number(v).toLocaleString("ru-RU", { maximumFractionDigits: 2 });
export const money = (v: any) => (v == null ? "—" : num(v) + " ₽");
export const route = (path: string) => {
  location.hash = path;
};
export async function api(
  path: string,
  body?: any,
  binary = false,
): Promise<any> {
  const form = body instanceof FormData;
  const resp = await fetch(
    "/api/" + path,
    body === undefined
      ? {}
      : {
          method: "POST",
          headers: {
            "X-Realty": "1",
            ...(!form ? { "Content-Type": "application/json" } : {}),
          },
          body: form ? body : JSON.stringify(body),
        },
  );
  if (!resp.ok)
    throw Error(
      (await resp.json().catch(() => ({}))).detail || "Действие не выполнено",
    );
  return binary ? resp.blob() : resp.json();
}
export function download(blob: Blob, name: string) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 30000);
}
export function useData(path: string, version?: any) {
  const [data, set] = useState<any>();
  const { note } = useStore();
  useEffect(() => {
    let on = true;
    set(undefined);
    if (path)
      api(path)
        .then((x) => {
          if (on) set(x);
        })
        .catch((e) => note(e.message));
    return () => {
      on = false;
    };
  }, [path, version]);
  return data;
}
export function Select({
  label,
  value,
  options,
  change,
  empty,
}: {
  label: string;
  value: string;
  options: string[];
  change: (v: string) => void;
  empty?: string;
}) {
  return (
    <label>
      {label}
      <select
        aria-label={label}
        value={value}
        onChange={(e) => change(e.target.value)}
      >
        {empty !== undefined && <option value="">{empty}</option>}
        {options.map((o) => (
          <option key={o}>{o}</option>
        ))}
      </select>
    </label>
  );
}
export function Modal({
  title,
  close,
  children,
}: {
  title: string;
  close: () => void;
  children: ReactNode;
}) {
  return (
    <dialog
      ref={(e) => {
        if (e && !e.open) e.showModal();
      }}
      onCancel={close}
    >
      <header>
        <h2>{title}</h2>
        <button aria-label="Закрыть" onClick={close}>
          <X />
        </button>
      </header>
      {children}
    </dialog>
  );
}
export function Export({
  ids,
  types = ["xlsx", "csv", "set"],
}: {
  ids: number[];
  types?: string[];
}) {
  const [fmt, set] = useState(types[0]);
  const { note } = useStore();
  const labels: Obj = {
    csv: "CSV",
    xlsx: "Excel",
    set: "PDF-подборка",
    compare: "PDF-сравнение",
    card: "PDF-карточка",
    research: "PDF-исследование",
  };
  return (
    <div className="row export">
      <select
        aria-label="Формат экспорта"
        value={fmt}
        onChange={(e) => set(e.target.value)}
      >
        {types.map((k) => (
          <option key={k} value={k}>
            {labels[k]}
          </option>
        ))}
      </select>
      <button
        disabled={!ids.length}
        onClick={async () => {
          try {
            download(
              await api("export/" + fmt, { ids }, true),
              "Realty-" +
                fmt +
                "." +
                (["xlsx", "csv"].includes(fmt) ? fmt : "pdf"),
            );
          } catch (e: any) {
            note(e.message);
          }
        }}
      >
        <ArrowDownToLine />
        Скачать
      </button>
    </div>
  );
}
export function Import({ close }: { close: () => void }) {
  const { labels, note, reload } = useStore();
  const [file, setFile] = useState<File>(),
    [sheet, S] = useState(0),
    [strategy, T] = useState("skip"),
    [r, R] = useState<Obj>(),
    [err, E] = useState(""),
    [busy, B] = useState(false),
    [page, P] = useState(0);
  async function load(
    f = file,
    s = sheet,
    t = strategy,
    m: any = r?.mapping,
    confirm = false,
  ) {
    if (!f || busy) return;
    B(true);
    E("");
    P(0);
    const fd = new FormData();
    fd.append("file", f);
    fd.append("sheet", String(s));
    fd.append("mapping", JSON.stringify(m ?? null));
    fd.append("strategy", t);
    if (confirm) fd.append("confirm", r!.stamp);
    try {
      const res = await api("import", fd);
      R(res);
      if (confirm) {
        await reload();
        note(
          "Добавлено " +
            res.counts.add +
            " · обновлено " +
            res.counts.update +
            " · пропущено " +
            res.counts.skip +
            " · ошибок " +
            res.counts.error,
        );
        close();
      }
    } catch (e: any) {
      E(e.message);
      R(undefined);
    } finally {
      B(false);
    }
  }
  function choose(f?: File) {
    if (f && !busy) {
      setFile(f);
      S(0);
      R(undefined);
      load(f, 0, strategy, null);
    }
  }
  return (
    <Modal title="Импорт объектов" close={close}>
      <div className="stack">
        <label
          className="drop"
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault();
            choose(e.dataTransfer.files[0]);
          }}
        >
          <strong>
            {file?.name || "Перетащите файл или выберите его на компьютере"}
          </strong>
          XLSX или CSV · до 5 МБ · 3000 строк
          <span className="badge">
            {file ? "Выбрать другой файл" : "Выбрать файл"}
          </span>
          <input
            disabled={busy}
            type="file"
            accept=".xlsx,.csv"
            onChange={(e) => {
              choose(e.target.files?.[0]);
              e.target.value = "";
            }}
          />
        </label>
        <a href="/api/template">Скачать пустой шаблон Excel</a>
        {err && <p role="alert">{err}</p>}
        {busy && <p>Обрабатываем файл…</p>}
        {r && (
          <fieldset disabled={busy} className="stack">
            <div className="row">
              <Select
                label="Лист"
                options={r.sheets}
                value={r.sheets[sheet]}
                change={(v) => {
                  const s = r.sheets.indexOf(v);
                  S(s);
                  load(file, s, strategy, null);
                }}
              />
              <label>
                Совпадение ID или ссылки
                <select
                  value={strategy}
                  onChange={(e) => {
                    T(e.target.value);
                    load(file, sheet, e.target.value);
                  }}
                >
                  <option value="skip">Пропустить</option>
                  <option value="update">Обновить заполненные поля</option>
                </select>
              </label>
            </div>
            <details>
              <summary>
                Сопоставить столбцы · {Object.keys(r.mapping).length} из{" "}
                {Object.keys(labels).length}
              </summary>
              <div className="fields">
                {Object.entries(labels).map(([k, l]) => (
                  <label key={k}>
                    {l}
                    <select
                      value={r.mapping[k] ?? ""}
                      onChange={(e) => {
                        let m = { ...r.mapping };
                        delete m[k];
                        if (e.target.value !== "") {
                          for (const x in m)
                            if (m[x] === +e.target.value) delete m[x];
                          m[k] = +e.target.value;
                        }
                        load(file, sheet, strategy, m);
                      }}
                    >
                      <option value="">Не загружать</option>
                      {r.headers.map((h: string, i: number) => (
                        <option value={i} key={i}>
                          {i + 1}. {h}
                        </option>
                      ))}
                    </select>
                  </label>
                ))}
              </div>
            </details>
            <strong>
              Новых {r.counts.add} · обновлений {r.counts.update} · пропусков{" "}
              {r.counts.skip} · ошибок {r.counts.error}
            </strong>
            <div className="scroll preview">
              <table>
                <thead>
                  <tr>
                    {[
                      "Строка",
                      "Действие",
                      "Объект",
                      "Город",
                      "м²",
                      "Цена",
                      "Примечание",
                    ].map((h) => (
                      <th key={h}>{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {r.rows.slice(page * 50, page * 50 + 50).map((x: Obj) => (
                    <tr key={x.line}>
                      <td>{x.line}</td>
                      <td>
                        {
                          (
                            {
                              add: "Добавить",
                              skip: "Пропустить",
                              error: "Ошибка",
                              update: "Обновить",
                            } as Obj
                          )[x.action]
                        }
                      </td>
                      <td>{x.title}</td>
                      <td>{x.values?.city}</td>
                      <td>{num(x.values?.area)}</td>
                      <td>{money(x.values?.price)}</td>
                      <td>{x.reason || x.changes?.join(", ")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {r.rows.length > 50 && (
              <div className="row">
                <button disabled={!page} onClick={() => P(page - 1)}>
                  Назад
                </button>
                {page + 1} / {Math.ceil(r.rows.length / 50)}
                <button
                  disabled={(page + 1) * 50 >= r.rows.length}
                  onClick={() => P(page + 1)}
                >
                  Далее
                </button>
              </div>
            )}
            <div className="row">
              <button onClick={close}>Отмена</button>
              <button
                className="primary"
                disabled={!r.counts.add && !r.counts.update}
                onClick={() => {
                  if (
                    !r.counts.update ||
                    window.confirm(
                      "Перезаписать заполненные поля в " +
                        r.counts.update +
                        " карточках?",
                    )
                  )
                    load(file, sheet, strategy, r.mapping, true);
                }}
              >
                Подтвердить импорт
              </button>
            </div>
          </fieldset>
        )}
      </div>
    </Modal>
  );
}
