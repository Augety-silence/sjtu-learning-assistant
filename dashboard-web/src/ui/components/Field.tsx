import { type ReactNode, useId } from "react";

export interface FieldControlProps {
  id: string;
  "aria-describedby"?: string;
  "aria-invalid"?: true;
}

export interface FieldProps {
  id?: string;
  label: string;
  hint?: string;
  error?: string;
  required?: boolean;
  children: (control: FieldControlProps) => ReactNode;
}

/** 用 render prop 统一 label、说明与错误的关联，兼容 input/select/textarea。 */
export function Field({
  id: suppliedId,
  label,
  hint,
  error,
  required,
  children,
}: FieldProps) {
  const generatedId = useId();
  const id = suppliedId ?? generatedId;
  const description =
    [hint && `${id}-hint`, error && `${id}-error`].filter(Boolean).join(" ") ||
    undefined;
  return (
    <div className="sjtu-ui-field">
      <label htmlFor={id}>
        {label}
        {required && <span aria-hidden="true"> *</span>}
      </label>
      {children({
        id,
        "aria-describedby": description,
        "aria-invalid": error ? true : undefined,
      })}
      {hint && (
        <p id={`${id}-hint`} className="sjtu-ui-hint">
          {hint}
        </p>
      )}
      {error && (
        <p id={`${id}-error`} className="sjtu-ui-error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
