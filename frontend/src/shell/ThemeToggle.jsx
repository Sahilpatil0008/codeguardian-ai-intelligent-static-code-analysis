import React from 'react'
import { Moon, Sun } from 'lucide-react'
import { IconButton } from '../components/ui/Button.jsx'
import { useThemeContext } from './ShellContext.jsx'

export function ThemeToggle() {
  const { theme, toggle } = useThemeContext()
  const isDark = theme === 'dark'
  return (
    <IconButton
      aria-label={isDark ? 'Switch to light theme' : 'Switch to dark theme'}
      onClick={toggle}
      title={isDark ? 'Switch to light theme' : 'Switch to dark theme'}
    >
      {isDark ? <Sun className="size-4" /> : <Moon className="size-4" />}
    </IconButton>
  )
}
