import { createContext } from 'react'

/** Set by an always-dark container (the answer surface) so every chart inside it --
 * dashboard, story, investigation or search -- draws dark-theme text, whatever the
 * OS colour scheme is. `null` = follow the OS. */
export const ChartThemeContext = createContext(null)
