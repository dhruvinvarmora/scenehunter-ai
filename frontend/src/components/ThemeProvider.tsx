"use client";

import { createContext, useContext, useEffect, useState } from "react";

export type ThemeMode = "light" | "dark";
export type DensityMode = "comfortable" | "compact";

interface ThemeContextValue {
  theme: ThemeMode;
  density: DensityMode;
  setTheme: (theme: ThemeMode) => void;
  toggleTheme: () => void;
  setDensity: (density: DensityMode) => void;
}

const ThemeContext = createContext<ThemeContextValue>({
  theme: "light",
  density: "comfortable",
  setTheme: () => {},
  toggleTheme: () => {},
  setDensity: () => {},
});

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const [theme, setThemeState] = useState<ThemeMode>("light");
  const [density, setDensityState] = useState<DensityMode>("comfortable");

  useEffect(() => {
    const savedTheme = localStorage.getItem("scenehunter_theme_v3") as ThemeMode | null;
    const savedDensity = localStorage.getItem("scenehunter_density") as DensityMode | null;
    if (savedTheme === "dark" || savedTheme === "light") {
      setThemeState(savedTheme);
      document.documentElement.setAttribute("data-theme", savedTheme);
    } else {
      setThemeState("light");
      document.documentElement.setAttribute("data-theme", "light");
    }
    if (savedDensity === "compact" || savedDensity === "comfortable") {
      setDensityState(savedDensity);
      document.documentElement.setAttribute("data-density", savedDensity);
    } else {
      document.documentElement.setAttribute("data-density", "comfortable");
    }
  }, []);

  function setTheme(next: ThemeMode) {
    setThemeState(next);
    localStorage.setItem("scenehunter_theme_v3", next);
    document.documentElement.setAttribute("data-theme", next);
  }

  function toggleTheme() {
    setTheme(theme === "light" ? "dark" : "light");
  }

  function setDensity(next: DensityMode) {
    setDensityState(next);
    localStorage.setItem("scenehunter_density", next);
    document.documentElement.setAttribute("data-density", next);
  }

  return (
    <ThemeContext.Provider value={{ theme, density, setTheme, toggleTheme, setDensity }}>
      {children}
    </ThemeContext.Provider>
  );
}

export function useTheme() {
  return useContext(ThemeContext);
}
