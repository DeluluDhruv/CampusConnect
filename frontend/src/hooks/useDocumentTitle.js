import { useEffect } from 'react'

// Sets the browser tab title; helps screen reader users know which page they are on.
export default function useDocumentTitle(title) {
  useEffect(() => {
    document.title = title ? `${title} · CampusConnect` : 'CampusConnect'
  }, [title])
}
