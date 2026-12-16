import React, { createContext, useContext } from 'react'
import { useTheme } from '../state/useTheme.js'

const ShellContext = createContext(null)

export function ShellProvider({ children }) {
  const theme = useTheme()
  return <ShellContext.Provider value={theme}>{children}</ShellContext.Provider>
}

export function useThemeContext() {
  const ctx = useContext(ShellContext)
  if (!ctx) throw new Error('useThemeContext must be used inside <ShellProvider>')
  return ctx
}
