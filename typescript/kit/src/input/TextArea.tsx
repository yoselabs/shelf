import "../kit.css";

export interface TextAreaProps {
  label: string;
  placeholder?: string;
  value: string;
  disabled?: boolean;
  onChange: (text: string) => void;
}

export function TextArea({ label, placeholder, value, disabled = false, onChange }: TextAreaProps) {
  return (
    <label className="k-area">
      <span className="k-area-label">{label}</span>
      <textarea
        className="k-input k-area-text"
        dir="auto"
        rows={6}
        placeholder={placeholder}
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value)}
      />
    </label>
  );
}
