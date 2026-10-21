import { Link } from 'react-router-dom'

// One button component for the whole site. Pass `to` to render a router link,
// otherwise a real <button>. variant: primary | secondary | dark.
export default function Button({ variant = 'secondary', size, block, to, className = '', children, ...rest }) {
  const classes = ['btn', variant !== 'secondary' && `btn--${variant}`, size === 'small' && 'btn--small', block && 'btn--block', className]
    .filter(Boolean).join(' ')
  if (to) return <Link to={to} className={classes} {...rest}>{children}</Link>
  return <button type="button" className={classes} {...rest}>{children}</button>
}
