import { useEffect, useRef, type FormEvent, type KeyboardEvent } from "react";

import { MAX_ANSWER_CHARS } from "../api/types";

interface AnswerFormProps {
  value: string;
  onChange(value: string): void;
  onSubmit(): void;
  sending: boolean;
  /** Motivo por el que no se puede enviar ahora (bloqueo o límite de uso). */
  disabledReason?: string;
  label: string;
  submitLabel: string;
}

export function AnswerForm({ value, onChange, onSubmit, sending, disabledReason, label, submitLabel }: AnswerFormProps) {
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const empty = value.trim().length === 0;
  const disabled = sending || Boolean(disabledReason);

  // Al llegar una pregunta nueva, el cursor vuelve a la caja de respuesta.
  useEffect(() => {
    if (!sending) {
      inputRef.current?.focus();
    }
  }, [sending, label]);

  function submit() {
    if (!empty && !disabled) {
      onSubmit();
    }
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    submit();
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      submit();
    }
  }

  const nearLimit = value.length > MAX_ANSWER_CHARS * 0.9;

  return (
    <form className="answer-form" onSubmit={handleSubmit}>
      <label htmlFor="answer">{label}</label>
      <textarea
        id="answer"
        ref={inputRef}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={handleKeyDown}
        maxLength={MAX_ANSWER_CHARS}
        rows={6}
        disabled={disabled}
        aria-describedby="answer-help"
        placeholder="Escribe tu respuesta. Puedes incluir fragmentos de código."
      />
      <div className="answer-footer">
        <span id="answer-help" className={`hint ${nearLimit ? "hint-warn" : ""}`}>
          {value.length} / {MAX_ANSWER_CHARS} caracteres · Ctrl + Enter para enviar
        </span>
        <button type="submit" className="btn btn-primary" disabled={disabled || empty}>
          {sending ? "Enviando…" : submitLabel}
        </button>
      </div>
      {disabledReason && <p className="hint">{disabledReason}</p>}
    </form>
  );
}
