import { zodResolver } from "@hookform/resolvers/zod";
import { ApiError, unwrap } from "@pharmnetix/api-client";
import { Button, Dialog, Field, PasswordInput, toast } from "@pharmnetix/ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { api, type UserOut } from "@/lib/api";

const schema = z
  .object({
    new_password: z.string().min(8, "Use at least 8 characters.").max(128),
    confirm: z.string(),
  })
  .refine((v) => v.new_password === v.confirm, {
    path: ["confirm"],
    message: "The passwords do not match.",
  });
type Values = z.infer<typeof schema>;

export function ResetPasswordDialog({
  user,
  onClose,
}: {
  user: UserOut | null;
  onClose: () => void;
}) {
  const qc = useQueryClient();
  const form = useForm<Values>({ resolver: zodResolver(schema) });
  const { errors } = form.formState;

  useEffect(() => {
    if (user) form.reset({ new_password: "", confirm: "" });
  }, [user, form]);

  const mutation = useMutation({
    mutationFn: (v: Values) =>
      unwrap(
        api.POST("/api/v1/users/{user_id}/reset-password", {
          params: { path: { user_id: user?.id ?? 0 } },
          body: { new_password: v.new_password },
        }),
      ),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["users"] });
      toast.success("Password reset", {
        description: `${user?.full_name} was signed out everywhere and unlocked.`,
      });
      onClose();
    },
    onError: (error) =>
      toast.error(error instanceof ApiError ? error.message : "Could not reset the password."),
  });

  return (
    <Dialog
      open={user !== null}
      onOpenChange={(o) => !o && onClose()}
      title="Reset password"
      description={user ? `Set a new password for ${user.full_name}. They will be signed out.` : ""}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" form="reset-form" variant="danger" loading={mutation.isPending}>
            Reset password
          </Button>
        </>
      }
    >
      <form
        id="reset-form"
        className="space-y-4"
        noValidate
        onSubmit={form.handleSubmit((v) => mutation.mutate(v))}
      >
        <Field label="New password" htmlFor="rp-new" error={errors.new_password?.message}>
          <PasswordInput
            id="rp-new"
            autoComplete="new-password"
            aria-invalid={!!errors.new_password}
            {...form.register("new_password")}
          />
        </Field>
        <Field label="Repeat password" htmlFor="rp-confirm" error={errors.confirm?.message}>
          <PasswordInput
            id="rp-confirm"
            autoComplete="new-password"
            aria-invalid={!!errors.confirm}
            {...form.register("confirm")}
          />
        </Field>
      </form>
    </Dialog>
  );
}
