export default function UserMessage({ text }: { text: string }) {
  return (
    <div className="ml-auto max-w-[80%] rounded-[18px] border border-line bg-white/10 px-4 py-2.5 text-[15px] whitespace-pre-wrap text-fg backdrop-blur-md">
      {text}
    </div>
  )
}
