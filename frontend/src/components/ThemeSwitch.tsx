import { Monitor, Moon, Sun } from "lucide-react";
import { useTheme, type ThemeChoice } from "../hooks/useTheme";

const CHOICES: { value: ThemeChoice; label: string; Icon: typeof Sun }[] = [
  { value: "light", label: "Light theme", Icon: Sun },
  { value: "dark", label: "Dark theme", Icon: Moon },
  { value: "system", label: "Match system theme", Icon: Monitor },
];

export function ThemeSwitch() {
  const [choice, setChoice] = useTheme();
  return (
    <div className="theme-switch" role="group" aria-label="Theme">
      {CHOICES.map(({ value, label, Icon }) => (
        <button
          key={value}
          type="button"
          className="theme-switch__option"
          aria-pressed={choice === value}
          aria-label={label}
          title={label}
          onClick={() => setChoice(value)}
        >
          <Icon size={15} aria-hidden />
        </button>
      ))}
    </div>
  );
}
