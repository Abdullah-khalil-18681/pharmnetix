import { zodResolver } from "@hookform/resolvers/zod";
import { ApiError, unwrap } from "@pharmnetix/api-client";
import { Button, Dialog, Field, PasswordInput, toast } from "@pharmnetix/ui";
import { useMutation } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { api } from "@/lib/api";

const schema = z
  .object({
    current_password: z.string().min(1, "Enter your current password."),
    new_password: z.string().min(8, "Use at least 8 characters.").max(128),
    confirm: z.string(),
  })
  .refine((v) => v.new_password === v.confirm, {
    path: ["confirm"],
    message: "The passwords do not match.",
  });
type Values = z.infer<typeof schema>;

export function ChangePasswordDialog({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const form = useForm<Values>({ resolver: zodResolver(schema) });
  const { errors } = form.formState;

  const mutation = useMutation({
    mutationFn: (v: Values) =>
      unwrap(
        api.POST("/api/v1/auth/password", {
          body: { current_password: v.current_password, new_password: v.new_password },
        }),
      ),
    onSuccess: () => {
      toast.success("Password changed", { description: "Other devices were signed out." });
      close(false);
    },
    onError: (error) => {
      if (error instanceof ApiError && error.code === "invalid_current_password") {
        form.setError("current_password", { message: error.message });
      } else {
        toast.error(error instanceof ApiError ? error.message : "Could not change the password.");
      }
    },
  });

  const close = (next: boolean) => {
    if (!next) form.reset();
    onOpenChange(next);
  };

  return (
    <Dialog
      open={open}
      onOpenChange={close}
      title="Change password"
      description="You stay signed in here; other devices will be signed out."
      footer={
        <>
          <Button variant="ghost" onClick={() => close(false)}>
            Cancel
          </Button>
          <Button type="submit" form="change-password" loading={mutation.isPending}>
            Change password
          </Button>
        </>
      }
    >
      <form
        id="change-password"
        className="space-y-4"
        noValidate
        onSubmit={form.handleSubmit((v) => mutation.mutate(v))}
      >
        <Field
          label="Current password"
          htmlFor="cp-current"
          error={errors.current_password?.message}
        >
          <PasswordInput
            id="cp-current"
            autoComplete="current-password"
            aria-invalid={!!errors.current_password}
            {...form.register("current_password")}
          />
        </Field>
        <Field
          label="New password"
          htmlFor="cp-new"
          error={errors.new_password?.message}
          hint="At least 8 characters. A short phrase is easier to remember."
        >
          <PasswordInput
            id="cp-new"
            autoComplete="new-password"
            aria-invalid={!!errors.new_password}
            {...form.register("new_password")}
          />
        </Field>
        <Field label="Repeat new password" htmlFor="cp-confirm" error={errors.confirm?.message}>
          <PasswordInput
            id="cp-confirm"
            autoComplete="new-password"
            aria-invalid={!!errors.confirm}
            {...form.register("confirm")}
          />
        </Field>
      </form>
    </Dialog>
  );
}
