import { forwardRef, HTMLAttributes, ImgHTMLAttributes } from 'react'
import { clsx } from 'clsx'
import { twMerge } from 'tailwind-merge'

interface AvatarProps extends HTMLAttributes<HTMLDivElement> {
  src?: string
  alt?: string
  fallback?: string
  size?: 'sm' | 'md' | 'lg' | 'xl'
}

const sizes = {
  sm: 'h-8 w-8 text-xs',
  md: 'h-10 w-10 text-sm',
  lg: 'h-12 w-12 text-base',
  xl: 'h-16 w-16 text-lg',
}

const Avatar = forwardRef<HTMLDivElement, AvatarProps>(
  ({ className, src, alt, fallback, size = 'md', ...props }, ref) => {
    const [imgError, setImgError] = React.useState(false)

    if (src && !imgError) {
      return (
        <div
          ref={ref}
          className={twMerge('relative inline-flex shrink-0 overflow-hidden rounded-full', sizes[size], className)}
          {...props}
        >
          <img
            src={src}
            alt={alt || ''}
            onError={() => setImgError(true)}
            className="aspect-square h-full w-full object-cover"
          />
        </div>
      )
    }

    const initials = fallback
      ? fallback
          .split(' ')
          .map((n) => n[0])
          .join('')
          .toUpperCase()
          .slice(0, 2)
      : '?'

    return (
      <div
        ref={ref}
        className={twMerge(
          'inline-flex items-center justify-center rounded-full bg-muted font-medium',
          sizes[size],
          className
        )}
        {...props}
      >
        {initials}
      </div>
    )
  }
)
Avatar.displayName = 'Avatar'

export { Avatar }