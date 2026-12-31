import { useState, type InputHTMLAttributes } from "react";
import { Eye, EyeOff } from "lucide-react";

type Props = Omit<InputHTMLAttributes<HTMLInputElement>, "type">;

/** A password or token field with a show/hide toggle. Takes the same props as <input dir="auto">. */
export function PasswordInput({ className = "input", ...props }: Props) {
  const [isVisible, setVisible] = useState(false);
  const label = isVisible ? "Hide value" : "Show value";
  return (
    <span className="password-input">
      <input {...props} className={className} type={isVisible ? "text" : "password"} />
      <button
        type="button"
        className="password-input__toggle"
        aria-label={label}
        title={label}
        aria-controls={props.id}
        onClick={() => setVisible(!isVisible)}
      >
        {isVisible ? <EyeOff size={16} aria-hidden /> : <Eye size={16} aria-hidden />}
      </button>
    </span>
  );
}
