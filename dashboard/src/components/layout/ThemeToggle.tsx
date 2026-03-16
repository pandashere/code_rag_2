import { useTheme } from '../../hooks/useTheme'

export function ThemeToggle() {
  const { theme, toggleTheme } = useTheme()
  return <button className="theme-toggle" onClick={toggleTheme}>Theme: {theme}</button>
}
