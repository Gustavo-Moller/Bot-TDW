module.exports = {
  darkMode: "class",
  content: ["./panel/templates/**/*.html"],
  safelist: [
    "bg-slate-800",
    "text-white",
    "text-slate-400",
    "text-primary",
    "border-emerald-500/40",
    "text-emerald-300",
    "bg-emerald-500/10",
    "border-amber-500/40",
    "text-amber-300",
    "bg-amber-500/10",
    "border-slate-700",
    "text-slate-300",
    "bg-slate-800/40",
    "bg-slate-800/50",
    "slide-out-to-right-full",
    "fade-out",
    "ring-2",
    "ring-red-300",
    "opacity-40",
    "pointer-events-none",
  ],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Inter", "system-ui", "-apple-system", "Segoe UI", "sans-serif"],
      },
      colors: {
        border: "hsl(var(--border))",
        input: "hsl(var(--input))",
        ring: "hsl(var(--ring))",
        background: "hsl(var(--background))",
        foreground: "hsl(var(--foreground))",
        primary: {
          DEFAULT: "hsl(var(--primary))",
          foreground: "hsl(var(--primary-foreground))",
        },
        secondary: {
          DEFAULT: "hsl(var(--secondary))",
          foreground: "hsl(var(--secondary-foreground))",
        },
        destructive: {
          DEFAULT: "hsl(var(--destructive))",
          foreground: "hsl(var(--destructive-foreground))",
        },
        muted: {
          DEFAULT: "hsl(var(--muted))",
          foreground: "hsl(var(--muted-foreground))",
        },
        accent: {
          DEFAULT: "hsl(var(--accent))",
          foreground: "hsl(var(--accent-foreground))",
        },
        popover: {
          DEFAULT: "hsl(var(--popover))",
          foreground: "hsl(var(--popover-foreground))",
        },
        card: {
          DEFAULT: "hsl(var(--card))",
          foreground: "hsl(var(--card-foreground))",
        },
      },
    },
  },
  plugins: [],
};
