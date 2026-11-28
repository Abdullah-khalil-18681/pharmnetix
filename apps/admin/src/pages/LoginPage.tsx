import { zodResolver } from "@hookform/resolvers/zod";
import { ApiError } from "@pharmnetix/api-client";
import { Backdrop, Button, Field, Input, PasswordInput, springSnappy } from "@pharmnetix/ui";
import { CircleAlert, Clock, Pill, ShieldCheck, UserRound } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Navigate, useLocation, useNavigate } from "react-router";
import { z } from "zod";
import { useSession } from "@/auth/context";

const schema = z.object({
  username: z.string().trim().min(1, "Enter your username."),
  password: z.string().min(1, "Enter your password."),
});
type Values = z.infer<typeof schema>;

type LocationState = { from?: string; expired?: boolean } | null;

export function LoginPage() {
  const { me, signIn, signingIn } = useSession();
  const navigate = useNavigate();
  const state = useLocation().state as LocationState;
  const [serverError, setServerError] = useState<string | null>(null);

  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<Values>({ resolver: zodResolver(schema) });

  if (me) return <Navigate to={state?.from ?? "/"} replace />;

  const onSubmit = handleSubmit(async ({ username, password }) => {
    setServerError(null);
    try {
      await signIn(username, password);
      navigate(state?.from ?? "/", { replace: true });
    } catch (error) {
      setServerError(
        error instanceof ApiError ? error.message : "Something went wrong. Please try again.",
      );
    }
  });

  const showExpired = state?.expired && state.from && state.from !== "/" && !serverError;

  return (
    <div className="grid min-h-dvh place-items-center px-4 py-10">
      <Backdrop />
      <motion.div
        initial={{ opacity: 0, y: 16, scale: 0.98 }}
        animate={{ opacity: 1, y: 0, scale: 1 }}
        transition={{ ...springSnappy, delay: 0.05 }}
        className="w-full max-w-[400px]"
      >
        <div className="glass-strong rounded-[1.75rem] p-8 sm:p-9">
          <motion.div
            initial={{ opacity: 0, scale: 0.8, rotate: -8 }}
            animate={{ opacity: 1, scale: 1, rotate: 0 }}
            transition={{ ...springSnappy, delay: 0.15 }}
            className="mb-6 grid size-12 place-items-center rounded-2xl bg-gradient-to-br from-brand-400 to-brand-700 text-white shadow-[0_10px_28px_-10px] shadow-brand-700/70"
          >
            <Pill className="size-6" strokeWidth={2} />
          </motion.div>

          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Welcome back</h1>
          <p className="mt-1 text-sm text-slate-500">Sign in to the PharmNetix console.</p>

          <AnimatePresence initial={false}>
            {(serverError || showExpired) && (
              <motion.div
                key={serverError ? "error" : "expired"}
                initial={{ opacity: 0, height: 0, marginTop: 0 }}
                animate={{ opacity: 1, height: "auto", marginTop: 20 }}
                exit={{ opacity: 0, height: 0, marginTop: 0 }}
                className="overflow-hidden"
              >
                <div
                  role="alert"
                  className={
                    serverError
                      ? "flex gap-2.5 rounded-xl border border-rose-200/80 bg-rose-50/80 p-3 text-[13px] text-rose-700"
                      : "flex gap-2.5 rounded-xl border border-amber-200/80 bg-amber-50/80 p-3 text-[13px] text-amber-800"
                  }
                >
                  {serverError ? (
                    <CircleAlert className="mt-px size-4 shrink-0" />
                  ) : (
                    <Clock className="mt-px size-4 shrink-0" />
                  )}
                  {serverError ?? "Your session ended. Please sign in again to continue."}
                </div>
              </motion.div>
            )}
          </AnimatePresence>

          <form onSubmit={onSubmit} className="mt-6 space-y-4" noValidate>
            <Field label="Username" htmlFor="username" error={errors.username?.message}>
              <Input
                id="username"
                icon={UserRound}
                autoComplete="username"
                autoFocus
                aria-invalid={!!errors.username}
                {...register("username")}
              />
            </Field>
            <Field label="Password" htmlFor="password" error={errors.password?.message}>
              <PasswordInput
                id="password"
                autoComplete="current-password"
                aria-invalid={!!errors.password}
                {...register("password")}
              />
            </Field>
            <Button type="submit" size="lg" className="mt-2 w-full" loading={signingIn}>
              Sign in
            </Button>
          </form>
        </div>

        <p className="mt-5 flex items-center justify-center gap-1.5 text-xs text-slate-500">
          <ShieldCheck className="size-3.5" />
          Staff access only. Every sign-in is recorded.
        </p>
      </motion.div>
    </div>
  );
}
