/**
 * Shared motion presets. Animation is short (<= 350 ms), eases out, and only moves things a few
 * pixels: it should guide the eye, never slow the cashier down. `MotionConfig reducedMotion="user"`
 * in each app turns movement off for users who ask their OS for reduced motion.
 */
import type { Transition, Variants } from "motion/react";

export const easeOutSoft = [0.22, 1, 0.36, 1] as const;

export const springSnappy: Transition = { type: "spring", stiffness: 420, damping: 32, mass: 0.8 };

export const fadeUp = {
  initial: { opacity: 0, y: 8 },
  animate: { opacity: 1, y: 0 },
  exit: { opacity: 0, y: -4 },
  transition: { duration: 0.32, ease: easeOutSoft },
} as const;

export const listContainer: Variants = {
  hidden: {},
  show: { transition: { staggerChildren: 0.03, delayChildren: 0.04 } },
};

export const listItem: Variants = {
  hidden: { opacity: 0, y: 6 },
  show: { opacity: 1, y: 0, transition: { duration: 0.28, ease: easeOutSoft } },
};
